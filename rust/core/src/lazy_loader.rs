//! Port of `src/wrench/core/lazy_loader.py`: lazy import utilities
//! supporting explicit deferred module loading (PEP 810 compatibility).
//!
//! Rust has no runtime `importlib`/`sys.modules`; the Python proxy is modeled
//! as a deferred [`LazyProxyModule`] that resolves on first access against an
//! explicit [`ModuleRegistry`] using an injected loader closure, preserving
//! the original semantics: no load before an attribute access, reuse of an
//! already-loaded (non-proxy) registry entry, removal/replacement of a
//! registry entry that is itself a proxy, caching, and the exact deferred
//! repr string.

use std::any::Any;
use std::cell::RefCell;
use std::collections::HashMap;
use std::fmt;
use std::rc::Rc;

/// Minimal analog of `types.ModuleType`: a loaded Rust module is any
/// `'static` value the loader returns. `module_repr` backs the proxy's
/// `__repr__` delegation; `as_any` permits `isinstance(..., LazyProxyModule)`
/// style proxy detection and attribute access in tests/callers.
pub trait ModuleObject: Any {
    fn module_repr(&self) -> String;
    fn as_any(&self) -> &dyn Any;
}

/// A loaded (or proxy) module handle stored in a [`ModuleRegistry`].
pub type Module = Rc<dyn ModuleObject>;

/// Analog of Python's global `sys.modules`, passed explicitly in Rust.
/// A proxy itself can be inserted here (it implements [`ModuleObject`]),
/// matching `isinstance(sys.modules[name], LazyProxyModule)`.
pub type ModuleRegistry = HashMap<String, Module>;

/// A proxy module that defers actual loading until an attribute is accessed.
pub struct LazyProxyModule {
    target_name: String,
    loaded_module: RefCell<Option<Module>>,
    loader: Box<dyn Fn(&str) -> Module>,
}

impl LazyProxyModule {
    /// Create a deferred proxy for `target_name`. `loader` is the Rust
    /// counterpart of `importlib.import_module` and is invoked at most once,
    /// on the first resolve.
    pub fn new(
        target_name: impl Into<String>,
        loader: impl Fn(&str) -> Module + 'static,
    ) -> Self {
        Self {
            target_name: target_name.into(),
            loaded_module: RefCell::new(None),
            loader: Box::new(loader),
        }
    }

    pub fn target_name(&self) -> &str {
        &self.target_name
    }

    /// Mirrors `_resolve()`: return the cached module, otherwise if
    /// `sys_modules` already holds a non-proxy module under this name use it,
    /// otherwise remove any existing entry, invoke the loader, and register
    /// the loaded module.
    pub fn resolve(&self, sys_modules: &mut ModuleRegistry) -> Module {
        if let Some(loaded) = self.loaded_module.borrow().as_ref() {
            return Rc::clone(loaded);
        }

        if let Some(existing) = sys_modules.get(&self.target_name) {
            let is_proxy = existing
                .as_any()
                .downcast_ref::<LazyProxyModule>()
                .is_some();
            if !is_proxy {
                let loaded = Rc::clone(existing);
                *self.loaded_module.borrow_mut() = Some(Rc::clone(&loaded));
                return loaded;
            }
        }

        sys_modules.remove(&self.target_name);
        let loaded = (self.loader)(&self.target_name);
        sys_modules.insert(self.target_name.clone(), Rc::clone(&loaded));
        *self.loaded_module.borrow_mut() = Some(Rc::clone(&loaded));
        loaded
    }

    /// Rust counterpart of `__getattr__`: resolve the module, then run an
    /// accessor against it. (Rust attribute names are static; callers supply
    /// the concrete accessor instead of an attribute-name string.)
    pub fn get_attribute<R>(
        &self,
        sys_modules: &mut ModuleRegistry,
        accessor: impl FnOnce(&dyn Any) -> R,
    ) -> R {
        let module = self.resolve(sys_modules);
        accessor(module.as_any())
    }

    /// Mirrors `__repr__`: delegate to the loaded module once resolved,
    /// otherwise show the deferred placeholder.
    pub fn module_repr(&self) -> String {
        let loaded = self.loaded_module.borrow().clone();
        match loaded {
            Some(module) => module.module_repr(),
            None => format!("<LazyProxyModule '{}' (deferred)>", self.target_name),
        }
    }
}

impl ModuleObject for LazyProxyModule {
    fn module_repr(&self) -> String {
        LazyProxyModule::module_repr(self)
    }

    fn as_any(&self) -> &dyn Any {
        self
    }
}

impl fmt::Display for LazyProxyModule {
    fn fmt(&self, f: &mut fmt::Formatter<'_>) -> fmt::Result {
        f.write_str(&self.module_repr())
    }
}

/// Result of [`lazy_import`]: an already-loaded registry module is returned
/// directly, otherwise a new unregistered proxy is returned.
pub enum LazyImport {
    Existing(Module),
    Proxy(Rc<LazyProxyModule>),
}

/// Explicitly declare a lazy import for a module.
///
/// Mirrors `lazy_import(name)`: if `sys_modules` already contains a non-proxy
/// module under `name`, return it; otherwise return a new proxy (not yet
/// inserted into `sys_modules`).
pub fn lazy_import(
    sys_modules: &ModuleRegistry,
    name: &str,
    loader: impl Fn(&str) -> Module + 'static,
) -> LazyImport {
    if let Some(existing) = sys_modules.get(name) {
        let is_proxy = existing
            .as_any()
            .downcast_ref::<LazyProxyModule>()
            .is_some();
        if !is_proxy {
            return LazyImport::Existing(Rc::clone(existing));
        }
    }
    LazyImport::Proxy(Rc::new(LazyProxyModule::new(name, loader)))
}

#[cfg(test)]
mod tests {
    use super::*;
    use std::cell::Cell;

    struct FakeModule {
        value: i32,
    }

    impl ModuleObject for FakeModule {
        fn module_repr(&self) -> String {
            format!("<module Fake value={}>", self.value)
        }

        fn as_any(&self) -> &dyn Any {
            self
        }
    }

    fn fake_loader(calls: Rc<Cell<usize>>, value: i32) -> impl Fn(&str) -> Module + 'static {
        move |name| {
            assert!(name == "colorsys" || name == "math" || name == "json");
            calls.set(calls.get() + 1);
            Rc::new(FakeModule { value }) as Module
        }
    }

    #[test]
    fn lazy_loader_defers_import_until_resolve_then_caches() {
        let calls = Rc::new(Cell::new(0));
        let mut sys_modules = ModuleRegistry::new();

        let import = lazy_import(&sys_modules, "colorsys", fake_loader(Rc::clone(&calls), 42));
        let proxy = match import {
            LazyImport::Proxy(proxy) => proxy,
            LazyImport::Existing(_) => panic!("expected a deferred proxy"),
        };

        assert_eq!(calls.get(), 0);
        assert!(!sys_modules.contains_key("colorsys"));
        assert_eq!(
            proxy.module_repr(),
            "<LazyProxyModule 'colorsys' (deferred)>"
        );

        let loaded = proxy.resolve(&mut sys_modules);
        assert_eq!(calls.get(), 1);
        assert!(sys_modules.contains_key("colorsys"));
        assert_eq!(
            loaded.as_any().downcast_ref::<FakeModule>().unwrap().value,
            42
        );
        assert_eq!(proxy.module_repr(), "<module Fake value=42>");

        // Second access is cached; loader is not invoked again.
        let again = proxy.resolve(&mut sys_modules);
        assert_eq!(calls.get(), 1);
        assert!(Rc::ptr_eq(&loaded, &again));
    }

    #[test]
    fn get_attribute_resolves_then_delegates() {
        let calls = Rc::new(Cell::new(0));
        let mut sys_modules = ModuleRegistry::new();
        let proxy = match lazy_import(&sys_modules, "colorsys", fake_loader(Rc::clone(&calls), 7)) {
            LazyImport::Proxy(proxy) => proxy,
            LazyImport::Existing(_) => panic!("expected proxy"),
        };

        let value = proxy.get_attribute(&mut sys_modules, |module| {
            module.downcast_ref::<FakeModule>().map(|m| m.value)
        });
        assert_eq!(value, Some(7));
        assert_eq!(calls.get(), 1);
    }

    #[test]
    fn lazy_import_returns_already_loaded_module_directly() {
        let calls = Rc::new(Cell::new(0));
        let existing = Rc::new(FakeModule { value: 99 }) as Module;
        let mut sys_modules = ModuleRegistry::new();
        sys_modules.insert("math".to_string(), Rc::clone(&existing));

        match lazy_import(&sys_modules, "math", fake_loader(Rc::clone(&calls), 1)) {
            LazyImport::Existing(module) => {
                assert!(Rc::ptr_eq(&module, &existing));
            }
            LazyImport::Proxy(_) => panic!("expected existing module"),
        }
        assert_eq!(calls.get(), 0);
    }

    #[test]
    fn resolve_prefers_existing_non_proxy_registry_module_over_loader() {
        let calls = Rc::new(Cell::new(0));
        let mut sys_modules = ModuleRegistry::new();
        let proxy = match lazy_import(&sys_modules, "json", fake_loader(Rc::clone(&calls), 1)) {
            LazyImport::Proxy(proxy) => proxy,
            LazyImport::Existing(_) => panic!("expected proxy"),
        };

        let existing = Rc::new(FakeModule { value: 55 }) as Module;
        sys_modules.insert("json".to_string(), Rc::clone(&existing));

        let loaded = proxy.resolve(&mut sys_modules);
        assert_eq!(calls.get(), 0);
        assert!(Rc::ptr_eq(&loaded, &existing));
        assert!(Rc::ptr_eq(sys_modules.get("json").unwrap(), &existing));
        assert_eq!(proxy.module_repr(), "<module Fake value=55>");
    }

    #[test]
    fn resolve_replaces_existing_proxy_entry_and_lazy_import_ignores_existing_proxies() {
        let first_calls = Rc::new(Cell::new(0));
        let second_calls = Rc::new(Cell::new(0));
        let mut sys_modules = ModuleRegistry::new();

        let first_proxy =
            match lazy_import(&sys_modules, "colorsys", fake_loader(Rc::clone(&first_calls), 1)) {
                LazyImport::Proxy(proxy) => proxy,
                LazyImport::Existing(_) => panic!("expected proxy"),
            };
        // Simulate a proxy placed in sys.modules under its target name.
        sys_modules.insert(
            "colorsys".to_string(),
            Rc::clone(&first_proxy) as Module,
        );

        // lazy_import sees a proxy, so it returns a fresh proxy rather than
        // reusing the existing proxy object.
        let second_proxy =
            match lazy_import(&sys_modules, "colorsys", fake_loader(Rc::clone(&second_calls), 2)) {
                LazyImport::Proxy(proxy) => proxy,
                LazyImport::Existing(_) => panic!("expected proxy"),
            };
        assert!(!Rc::ptr_eq(&first_proxy, &second_proxy));

        let loaded = second_proxy.resolve(&mut sys_modules);
        assert_eq!(first_calls.get(), 0);
        assert_eq!(second_calls.get(), 1);
        assert_eq!(
            loaded.as_any().downcast_ref::<FakeModule>().unwrap().value,
            2
        );
        let registered = sys_modules.get("colorsys").unwrap();
        assert!(Rc::ptr_eq(registered, &loaded));
        assert!(registered
            .as_any()
            .downcast_ref::<LazyProxyModule>()
            .is_none());
    }
}
