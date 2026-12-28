import QtQuick
import QtQuick.Controls
import QtQuick.Layouts

// One on-device model: honest state (not installed / downloading / installed / loaded / failed),
// a progress bar while downloading, and actions that go to the Typen daemon. A model that ships
// with the app (`info.bundled`) is never downloaded or removed.
ColumnLayout {
    id: row
    property var info: ({})
    property bool daemonOnline: true
    signal action(string method, var params)

    readonly property string state: String(info.state || "not_installed")
    Layout.fillWidth: true
    spacing: 6

    RowLayout {
        Layout.fillWidth: true
        spacing: 12
        ColumnLayout {
            Layout.fillWidth: true
            spacing: 2
            Text {
                text: String(info.title || info.id || "")
                color: Theme.ink
                font.family: Theme.display
                font.pixelSize: Theme.fsBody
                font.weight: Font.DemiBold
            }
            Body {
                text: String(info.description || "")
                font.pixelSize: Theme.fsSmall
                wrapMode: Text.WordWrap
                Layout.fillWidth: true
            }
            Body {
                text: (info.size_mb && !info.bundled ? info.size_mb + " MB  ·  " : "") + String(info.license || "") + (info.fits_this_machine === false ? "  ·  needs more memory than this PC has" : "")
                font.family: Theme.mono
                font.pixelSize: 11
            }
        }
        Pill {
            label: row.state === "loaded" ? (info.bundled ? "built in, loaded" : "loaded in memory")
                : row.state === "installed" ? (info.bundled ? "built in, not loaded" : "downloaded, not loaded")
                : row.state === "downloading" ? "downloading " + Math.round((info.progress || 0) * 100) + "%"
                : row.state === "failed" ? "failed"
                : row.state === "unavailable" ? "unavailable"
                : "not downloaded"
            tone: row.state === "loaded" ? "ok" : (row.state === "failed" ? "proof" : "muted")
        }
        SecondaryButton {
            visible: row.state === "not_installed" || row.state === "failed"
            enabled: row.daemonOnline
            text: "Download"
            onClicked: row.action("install_local_model", { model_id: info.id })
        }
        GhostButton {
            visible: row.state === "downloading"
            text: "Cancel"
            onClicked: row.action("cancel_local_model_install", { model_id: info.id })
        }
        SecondaryButton {
            visible: row.state === "installed"
            enabled: row.daemonOnline
            text: "Load"
            onClicked: row.action("update_ai_settings", { load_local_model: true, model_id: info.id })
        }
        GhostButton {
            visible: row.state === "loaded"
            text: "Unload"
            onClicked: row.action("update_ai_settings", { unload_local_model: true })
        }
        GhostButton {
            visible: (row.state === "installed" || row.state === "loaded") && !info.bundled
            text: "Remove"
            onClicked: row.action("remove_local_model", { model_id: info.id })
        }
    }

    Rectangle {
        visible: row.state === "downloading"
        Layout.fillWidth: true
        height: 4
        radius: 2
        color: Theme.paper2
        Rectangle {
            width: parent.width * Math.max(0, Math.min(1, info.progress || 0))
            height: parent.height
            radius: 2
            color: Theme.proof
        }
    }

    Body {
        visible: String(info.error || "") !== ""
        text: String(info.error || "")
        color: Theme.proof
        font.pixelSize: Theme.fsSmall
        wrapMode: Text.WordWrap
        Layout.fillWidth: true
    }
}
