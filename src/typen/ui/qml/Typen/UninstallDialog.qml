import QtQuick
import QtQuick.Controls
import QtQuick.Layouts

// The same two-step prompt the Windows uninstaller shows, for installs with no uninstall hook
// (macOS and Linux). Step 1 warns that Typen Wrapped is lost if data is erased; step 2 offers
// keep (default) or erase, and erase needs an explicit tick.
Popup {
    id: dlg
    modal: true
    focus: true
    closePolicy: Popup.CloseOnEscape
    anchors.centerIn: Overlay.overlay
    width: 480
    padding: 24

    property int step: 1            // 1 warning, 2 choice, 3 done
    property bool keepData: true
    property bool confirmed: false
    property var result: ({})
    readonly property var info: bridge.uninstall || ({})
    readonly property bool viaInstaller: info.mode === "installer"

    function openFresh() {
        step = 1; keepData = true; confirmed = false; result = ({})
        open()
    }

    function run() {
        var raw = bridge.call("uninstall_typen", JSON.stringify({ keep_data: keepData, confirm_erase: confirmed && !keepData }))
        var res = JSON.parse(raw)
        if (res.ok) {
            result = res.result
            if (viaInstaller) { bridge.quitApp(); return }
            step = 3
        }
    }

    background: Rectangle {
        radius: Theme.radius
        color: Theme.surface
        border.color: Theme.lineStrong
    }
    Overlay.modal: Rectangle { color: Qt.rgba(0, 0, 0, 0.45) }

    contentItem: ColumnLayout {
        spacing: 14

        Eyebrow { label: dlg.step === 3 ? "Done" : "Uninstall Typen"; color: Theme.proof }

        // ---- step 1: warning
        ColumnLayout {
            visible: dlg.step === 1
            Layout.fillWidth: true
            spacing: 12
            Text {
                text: "Uninstall Typen?"
                color: Theme.ink; font.family: Theme.display; font.pixelSize: Theme.fsTitle; font.weight: Font.Bold
                Layout.fillWidth: true; wrapMode: Text.Wrap
            }
            Body {
                muted: false
                text: "Your Typen Wrapped history, including this year's sealed Wrapped, will be lost forever if you also erase your data."
            }
            Body {
                text: dlg.viaInstaller
                    ? "Typen's uninstaller opens next and asks what to do with your data."
                    : "On the next screen you can keep your data and preferences instead, so they come back if you reinstall Typen."
            }
            Body { font.pixelSize: Theme.fsSmall; text: String(dlg.info.honest_limits || "") }
            RowLayout {
                Layout.fillWidth: true
                spacing: 10
                Item { Layout.fillWidth: true }
                GhostButton { text: "Cancel uninstall"; onClicked: dlg.close() }
                PrimaryButton {
                    text: "Continue"
                    onClicked: dlg.viaInstaller ? dlg.run() : dlg.step = 2
                }
            }
        }

        // ---- step 2: keep or erase
        ColumnLayout {
            visible: dlg.step === 2
            Layout.fillWidth: true
            spacing: 12
            Text {
                text: "What should happen to your data?"
                color: Theme.ink; font.family: Theme.display; font.pixelSize: Theme.fsTitle; font.weight: Font.Bold
                Layout.fillWidth: true; wrapMode: Text.Wrap
            }
            Choice {
                options: [
                    { value: "keep", label: "Keep my data and preferences (recommended)" },
                    { value: "erase", label: "Erase everything permanently" }
                ]
                value: dlg.keepData ? "keep" : "erase"
                onPicked: function (v) { dlg.keepData = String(v) === "keep"; dlg.confirmed = false }
            }
            Body {
                text: dlg.keepData
                    ? "Only the program is removed. Your dictionary, snippets, settings and Typen Wrapped stay in " + String(dlg.info.data_dir || "your user folder") + " and are restored if you reinstall."
                    : "Removes all of it, including every Typen Wrapped year and any saved API keys. This cannot be undone."
            }
            RowLayout {
                visible: !dlg.keepData
                Layout.fillWidth: true
                spacing: 10
                Toggle { checked: dlg.confirmed; onToggled: dlg.confirmed = checked }
                Body {
                    muted: false
                    text: "I understand my Typen Wrapped history will be lost forever."
                    color: Theme.proof
                }
            }
            RowLayout {
                Layout.fillWidth: true
                spacing: 10
                GhostButton { text: "Back"; onClicked: dlg.step = 1 }
                Item { Layout.fillWidth: true }
                GhostButton { text: "Cancel uninstall"; onClicked: dlg.close() }
                PrimaryButton {
                    danger: !dlg.keepData
                    enabled: dlg.keepData || dlg.confirmed
                    text: dlg.keepData ? "Uninstall, keep my data" : "Uninstall and erase"
                    onClicked: dlg.run()
                }
            }
        }

        // ---- step 3: done
        ColumnLayout {
            visible: dlg.step === 3
            Layout.fillWidth: true
            spacing: 12
            Text {
                text: dlg.result.program_removed ? "Typen has been removed." : "Almost done."
                color: Theme.ink; font.family: Theme.display; font.pixelSize: Theme.fsTitle; font.weight: Font.Bold
                Layout.fillWidth: true; wrapMode: Text.Wrap
            }
            Body {
                text: dlg.result.kept_data
                    ? "Your data is kept and will be restored if you reinstall Typen."
                    : "Your Typen data has been erased."
            }
            Body {
                visible: !!dlg.result.manual_command
                font.family: Theme.mono
                text: "Finish removing the program with:  " + String(dlg.result.manual_command || "")
            }
            RowLayout {
                Layout.fillWidth: true
                Item { Layout.fillWidth: true }
                PrimaryButton { text: "Close Typen"; onClicked: bridge.quitApp() }
            }
        }
    }
}
