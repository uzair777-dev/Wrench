// Minimal C++ harness for the Phase 0 cxx-qt spike.
//
// The live Wrench UI is Python/PySide6, so a real drop-in replacement of the
// Python `CIIconWidget` inside its QWidget tree is not practical for a
// throwaway spike. This harness instead instantiates the Rust QObject
// (`wrench::spike::CiiIconStatus`) on the Qt main thread and drives a QLabel
// from its `status` property and `statusChanged` signal, using the same
// state -> icon/color/tooltip mapping as `CIIconWidget`
// (src/wrench/ui/forge_panel/badges.py and CI_STATUS_CONFIG in
// src/wrench/ui/theme.py). The QLabel is the stand-in for the widget in
// pr_detail_tab.py; the background loop is the analog of the async CI fetch
// that later calls `_on_ci_loaded` -> `ci_icon.set_status(status)`.

#include <QApplication>
#include <QCoreApplication>
#include <QLabel>
#include <QObject>
#include <QString>
#include <QThread>
#include <QTimer>
#include <QVariantMap>

#include <cstdint>
#include <cstdio>
#include <cstdlib>
#include <iostream>

#include "wrench-cxx-qt-poc/harness_ffi.h"
#include "wrench-cxx-qt-poc/src/bin/harness.cxxqt.h"

namespace wrench::spike {

namespace {

struct CiConfig {
    const char* icon;
    const char* light;
    const char* dark;
    const char* default_desc;
};

// Copied from src/wrench/ui/theme.py CI_STATUS_CONFIG.
CiConfig ci_config(const QString& state) {
    if (state == QLatin1String("success"))
        return {"\u2714", "#216e39", "#a6e3a1",
                "CI: Success \u2014 all checks passed"};
    if (state == QLatin1String("failure"))
        return {"\u2716", "#d20f39", "#f38ba8",
                "CI: Failure \u2014 checks failed"};
    if (state == QLatin1String("pending"))
        return {"\u25cf", "#1153d6", "#89b4fa",
                "CI: Pending \u2014 checks in progress"};
    return {"\u25cb", "#5c5f77", "#a6adc8",
            "CI: No checks reported / unknown"};
}

// Mirrors CIIconWidget.set_status() for a light theme: icon as label text,
// description (or the default) as tooltip, state color as the stylesheet.
void render_like_ci_icon(QLabel& label, const QVariantMap& status) {
    const QString state = status.value(QStringLiteral("state")).toString();
    const QString description =
        status.value(QStringLiteral("description")).toString();
    const CiConfig config = ci_config(state);
    const QString tooltip =
        description.isEmpty() ? QString::fromUtf8(config.default_desc)
                              : description;

    label.setText(QString::fromUtf8(config.icon));
    label.setToolTip(tooltip);
    label.setStyleSheet(QStringLiteral("QLabel { color: %1; font-size: 14px; "
                                       "font-weight: bold; padding: 2px; }")
                            .arg(QString::fromLatin1(config.light)));
}

} // namespace

std::int32_t run_harness(std::int32_t iterations) {
    int argc = 1;
    char app_name[] = "ci_status_harness";
    char* argv[] = {app_name, nullptr};
    QApplication app(argc, argv);

    if (iterations <= 0) {
        std::cerr << "iterations must be positive\n";
        return 2;
    }

    CiiIconStatus model;
    QLabel ci_icon;
    ci_icon.setAlignment(Qt::AlignCenter);

    // Initial paint, matching CIIconWidget(None, self) -> unknown.
    render_like_ci_icon(ci_icon, model.property("status").toMap());

    QThread* const main_thread = QThread::currentThread();
    bool wrong_thread = false;
    bool torn_state = false;
    bool out_of_order = false;
    bool property_mismatch = false;
    bool timed_out = false;
    int received = 0;
    int last_index = 0;
    QString last_state;

    auto check_final = [&]() {
        const QVariantMap via_qt = model.property("status").toMap();
        const QVariantMap via_getter = model.getStatus();
        if (via_qt != via_getter)
            property_mismatch = true;

        const QString state = via_qt.value(QStringLiteral("state")).toString();
        const QString description =
            via_qt.value(QStringLiteral("description")).toString();
        const QString expected_desc =
            QStringLiteral("stress %1/%2 state %3")
                .arg(iterations)
                .arg(iterations)
                .arg(state);
        if (state != last_state || description != expected_desc)
            torn_state = true;
        if (ci_icon.text() != QString::fromUtf8(ci_config(state).icon))
            torn_state = true;
    };

    QObject::connect(&model, &CiiIconStatus::statusChanged, &app, [&]() {
        if (QThread::currentThread() != main_thread)
            wrong_thread = true;

        const QVariantMap status = model.property("status").toMap();
        render_like_ci_icon(ci_icon, status);

        const QString state =
            status.value(QStringLiteral("state")).toString();
        const QString description =
            status.value(QStringLiteral("description")).toString();
        const QString prefix = QStringLiteral("stress %1/%2 state ")
                                   .arg(last_index + 1)
                                   .arg(iterations);
        if (!description.startsWith(prefix) || !description.endsWith(state))
            torn_state = true;
        last_state = state;

        const CiConfig config = ci_config(state);
        if (ci_icon.text() != QString::fromUtf8(config.icon) ||
            ci_icon.toolTip() != description)
            torn_state = true;
        if (!description.startsWith(
                QStringLiteral("stress %1/").arg(received + 1)))
            out_of_order = true;
        ++received;
        last_index = received;

        if (received == iterations) {
            check_final();
            QCoreApplication::quit();
        } else if (received > iterations) {
            timed_out = true;
            QCoreApplication::exit(3);
        }
    });

    QTimer::singleShot(30000, &app, [&]() {
        timed_out = true;
        QCoreApplication::exit(4);
    });

    model.start_stress_test(iterations);
    app.exec();
    model.join_stress_test();

    if (received < iterations && !timed_out)
        torn_state = true;
    if (last_index != received)
        torn_state = true;

    const bool passed = !wrong_thread && !torn_state && !out_of_order &&
                        !property_mismatch && !timed_out &&
                        received == iterations;

    std::cout << "iterations=" << iterations << " received=" << received
              << " wrong_thread=" << wrong_thread
              << " torn_state=" << torn_state
              << " out_of_order=" << out_of_order
              << " property_mismatch=" << property_mismatch
              << " timed_out=" << timed_out
              << " final_state=" << last_state.toStdString()
              << " final_label=" << ci_icon.text().toStdString()
              << " result=" << (passed ? "PASS" : "FAIL") << std::endl;

    return passed ? 0 : 1;
}

} // namespace wrench::spike
