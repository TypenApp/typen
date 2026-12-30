import QtQuick
import QtQuick.Controls
import QtQuick.Layouts
import Typen

Page {
    id: page
    readonly property var ov: bridge.overview
    readonly property var ins: ov.insights || {}
    readonly property var session: ov.session || {}
    readonly property var last: session.last_correction || null
    readonly property var hook: ov.hook_status || {}
    readonly property bool paused: bridge.isPaused
    readonly property bool healthy: bridge.ipcConnected && !paused && ["active", "dry_run"].indexOf(String(hook.state)) >= 0
    property bool tryApplying: false
    property string tryGhostText: ""
    property double trySpaceAt: 0

    // Live counters while this page is visible.
    Timer {
        interval: 1000
        running: page.visible
        repeat: true
        onTriggered: bridge.refreshOverview()
    }

    PageHeader {
        number: "01"
        title: "Overview"
        lead: "Typen corrects as you type, everywhere. Here is what it is doing right now."
    }

    // --- Nickname (asked once) -----------------------------------------------
    Card {
        visible: bridge.settings.nickname_asked !== true && String(bridge.settings.user_nickname || "") === ""
        SectionTitle {
            title: "What should Typen call you?"
            description: "A first name or nickname. Typen Wrapped, your year-end recap, greets you by it. It stays on this computer unless you share a card. You can change it later on the Wrapped page."
        }
        RowLayout {
            Layout.fillWidth: true
            spacing: 8
            Field {
                id: nicknameField
                Layout.preferredWidth: 260
                maximumLength: 24
                placeholderText: "Your name or nickname"
                onAccepted: if (text.trim() !== "") saveNickname.clicked()
            }
            PrimaryButton {
                id: saveNickname
                text: "Save"
                enabled: nicknameField.text.trim() !== ""
                onClicked: bridge.setSettings(JSON.stringify({ user_nickname: nicknameField.text.trim(), nickname_asked: true }))
            }
            GhostButton { text: "Not now"; onClicked: bridge.setSetting("nickname_asked", true) }
            Item { Layout.fillWidth: true }
        }
    }

    // --- Status -----------------------------------------------------------
    Card {
        RowLayout {
            Layout.fillWidth: true
            spacing: 18
            Rectangle {
                width: 12; height: 12; radius: 6
                color: page.healthy ? Theme.ok : (page.paused ? Theme.inkFaint : Theme.proof)
                Layout.alignment: Qt.AlignTop
                Layout.topMargin: 8
                SequentialAnimation on opacity {
                    running: page.healthy
                    loops: Animation.Infinite
                    NumberAnimation { to: 0.35; duration: 1200; easing.type: Easing.InOutSine }
                    NumberAnimation { to: 1.0; duration: 1200; easing.type: Easing.InOutSine }
                }
            }
            ColumnLayout {
                Layout.fillWidth: true
                spacing: 4
                Text {
                    text: bridge.statusMessage
                    color: Theme.ink
                    font.family: Theme.display
                    font.pixelSize: Theme.fsTitle
                    font.weight: Font.Bold
                    font.letterSpacing: -0.5
                }
                Body { text: bridge.statusDetail }
                Body {
                    visible: hook.backend !== undefined && String(hook.backend) !== ""
                    text: "Hook: " + hook.backend + " · " + hook.state + (hook.detail ? " · " + hook.detail : "")
                    font.family: Theme.mono
                    font.pixelSize: 11
                }
            }
            PrimaryButton {
                text: page.paused ? "Resume" : "Pause"
                onClicked: bridge.togglePause()
                Layout.alignment: Qt.AlignTop
            }
        }
    }

    // --- Try it -------------------------------------------------------------
    Card {
        SectionTitle {
            title: "Try it"
            description: "Type a sentence with a few mistakes. Corrections land as you finish each word, and suggestions can be accepted with Tab (or a double space or Right Arrow, if you chose that in Corrections)."
        }
        Item {
            Layout.fillWidth: true
            implicitHeight: tryField.implicitHeight
            Field {
                id: tryField
                anchors.fill: parent
                placeholderText: "teh quick brown fox jumps over teh lazy dog. i recieved your mesage"
                Keys.onTabPressed: function(event) {
                    var choice = String(bridge.settings.predictive_accept_key || "tab")
                    if (page.tryGhostText !== "" && (choice === "both" || choice === "tab" || choice === "tab_space")) {
                        event.accepted = true
                        page.tryApplying = true
                        tryField.text = tryField.text + page.tryGhostText + " "
                        tryField.cursorPosition = tryField.text.length
                        page.tryGhostText = ""
                        page.tryApplying = false
                        applyTimer.interval = 30
                        applyTimer.restart()
                    } else {
                        event.accepted = false
                    }
                }
                Keys.onSpacePressed: function(event) {
                    var choice = String(bridge.settings.predictive_accept_key || "tab")
                    var now = Date.now()
                    if (
                        choice === "tab_space"
                        && page.tryGhostText !== ""
                        && tryField.cursorPosition >= tryField.text.length
                        && tryField.text.length > 0
                        && tryField.text.charAt(tryField.text.length - 1) === " "
                        && now - page.trySpaceAt <= 2000
                    ) {
                        event.accepted = true
                        page.tryApplying = true
                        tryField.text = tryField.text + page.tryGhostText + " "
                        tryField.cursorPosition = tryField.text.length
                        page.tryGhostText = ""
                        page.trySpaceAt = 0
                        page.tryApplying = false
                        applyTimer.interval = 30
                        applyTimer.restart()
                    } else {
                        page.trySpaceAt = now
                        event.accepted = false
                    }
                }
                Keys.onRightPressed: function(event) {
                    var choice = String(bridge.settings.predictive_accept_key || "tab")
                    if (
                        page.tryGhostText !== ""
                        && tryField.cursorPosition >= tryField.text.length
                        && choice === "both"
                    ) {
                        event.accepted = true
                        page.tryApplying = true
                        tryField.text = tryField.text + page.tryGhostText + " "
                        tryField.cursorPosition = tryField.text.length
                        page.tryGhostText = ""
                        page.tryApplying = false
                        applyTimer.interval = 30
                        applyTimer.restart()
                    } else {
                        event.accepted = false
                    }
                }
                onTextChanged: {
                    if (page.tryApplying)
                        return
                    page.tryGhostText = ""  // never leave a suggestion for text that has changed
                    var t = text
                    if (t.length === 0) {
                        page.tryGhostText = ""
                        return
                    }
                    var last = t.charAt(t.length - 1)
                    applyTimer.interval = " \n.,!?;:".indexOf(last) >= 0 ? 35 : 90
                    applyTimer.restart()
                }
            }
            Item {
                id: suggestion
                anchors.fill: parent
                visible: page.tryGhostText !== "" && tryField.activeFocus && tryField.cursorPosition >= tryField.text.length
                opacity: Math.max(0.4, Math.min(1.0, Number(bridge.settings.predictive_opacity || 100) / 100.0))
                readonly property bool inline: bridge.settings.predictive_display_style === "inline"
                readonly property int px: Math.max(10, Math.round(tryField.font.pixelSize * Number(bridge.settings.predictive_font_scale || 0.95)))

                Text {
                    id: ghostHint
                    visible: suggestion.inline
                    x: tryField.cursorRectangle.x + 2 + Number(bridge.settings.predictive_offset_x || 0)
                    y: tryField.cursorRectangle.y
                    height: tryField.cursorRectangle.height
                    verticalAlignment: Text.AlignVCenter
                    text: page.tryGhostText
                    color: Theme.inkFaint
                    font.family: tryField.font.family
                    font.pixelSize: suggestion.px
                }
                Rectangle {
                    id: pillHint
                    readonly property real wanted: tryField.cursorRectangle.x + 10 + Number(bridge.settings.predictive_pill_offset_x || 0)
                    readonly property bool fits: wanted + width <= suggestion.width - 4
                    visible: !suggestion.inline
                    x: fits ? wanted : Math.max(0, Math.min(tryField.cursorRectangle.x, suggestion.width - width))
                    y: fits
                        ? tryField.cursorRectangle.y + (tryField.cursorRectangle.height - height) / 2
                        : suggestion.height + 4
                    z: 2
                    width: pillRow.implicitWidth + 16
                    height: Math.max(20, suggestion.px + 7)
                    radius: height / 2
                    color: Theme.dark ? "#14161b" : "#ffffff"
                    border.width: 1
                    border.color: Theme.lineStrong

                    Row {
                        id: pillRow
                        anchors.centerIn: parent
                        spacing: 7
                        Text {
                            anchors.verticalCenter: parent.verticalCenter
                            width: Math.min(implicitWidth, 150)
                            elide: Text.ElideRight
                            text: page.tryGhostText
                            color: Theme.ink
                            font.family: tryField.font.family
                            font.pixelSize: suggestion.px
                            font.weight: Font.DemiBold
                        }
                        Rectangle {
                            anchors.verticalCenter: parent.verticalCenter
                            width: pillKey.implicitWidth + 8
                            height: pillKey.implicitHeight + 2
                            radius: 3
                            color: "transparent"
                            border.width: 1
                            border.color: Theme.lineStrong
                            Text {
                                id: pillKey
                                anchors.centerIn: parent
                                text: bridge.settings.predictive_accept_key === "tab_space" ? "Tab / ␣␣" : "Tab"
                                color: Theme.inkMuted
                                font.family: tryField.font.family
                                font.pixelSize: Math.max(9, Math.round(suggestion.px * 0.68))
                            }
                        }
                    }
                }
            }
        }
        Timer {
            id: applyTimer
            interval: 40
            onTriggered: {
                var typed = tryField.text
                if (typed.trim() === "") {
                    page.tryGhostText = ""
                    return
                }
                var payload = JSON.parse(bridge.tryTextPredict(typed))
                var result = String(payload.result !== undefined ? payload.result : typed)
                page.tryGhostText = String(payload.prediction || "")
                if (result === typed)
                    return
                var atEnd = tryField.cursorPosition >= typed.length
                var pos = tryField.cursorPosition
                page.tryApplying = true
                tryField.text = result
                tryField.cursorPosition = atEnd ? result.length : Math.min(result.length, Math.max(0, pos + result.length - typed.length))
                page.tryApplying = false
            }
        }
    }

    // --- Counters ---------------------------------------------------------
    Card {
        RowLayout {
            Layout.fillWidth: true
            SectionTitle {
                title: "Typing insights"
                description: "Counts only, kept on this computer. Typen never stores your sentences. A separate, sealed Typen Wrapped recap is built each year."
                Layout.fillWidth: true
            }
            GhostButton { text: "Reset"; onClicked: bridge.call("reset_insights", "{}") }
        }
        GridLayout {
            Layout.fillWidth: true
            columns: 4
            columnSpacing: 28
            rowSpacing: 16
            Stat { label: "This session"; value: String(session.corrections || 0); highlight: true }
            Stat { label: "Spelling"; value: String(ins.spelling_corrections || 0) }
            Stat { label: "Context"; value: String(ins.contextual_corrections || 0) }
            Stat { label: "Punctuation & caps"; value: String(ins.punctuation_and_caps_fixes || 0) }
            Stat { label: "Words seen"; value: String(ins.words_evaluated || 0) }
            Stat { label: "Snippets"; value: String(ins.snippets_expanded || 0) }
            Stat { label: "Undone"; value: String(ins.corrections_undone || 0) }
            Stat { label: "Keystrokes saved"; value: String(ins.keystrokes_saved || 0) }
        }
        Divider {}
        RowLayout {
            Layout.fillWidth: true
            spacing: 8
            Eyebrow { label: "Last fix" }
            Text {
                visible: page.last !== null
                text: page.last ? (page.last.original + "  →  " + page.last.replacement) : ""
                color: Theme.ink
                font.family: Theme.sans
                font.pixelSize: Theme.fsBody
            }
            Pill {
                visible: page.last !== null
                label: page.last ? String(page.last.reason).replace(/_/g, " ").toLowerCase() : ""
            }
            Body {
                visible: page.last === null
                text: "Nothing corrected yet this session."
                font.pixelSize: Theme.fsSmall
            }
            Item { Layout.fillWidth: true }
            Body {
                text: "Hold Esc for " + Number(ov.hold_esc_seconds || 10).toFixed(0) + " s to pause or resume"
                font.pixelSize: Theme.fsSmall
                horizontalAlignment: Text.AlignRight
            }
        }
    }

    // --- Quick toggles ---------------------------------------------------
    Card {
        SectionTitle { title: "Quick switches"; description: "The four behaviours people change most. Everything else is under Corrections." }
        ToggleRow { key: "enable_spelling"; label: "Spelling corrections" }
        ToggleRow { key: "enable_auto_capitalise"; label: "Capitalisation" }
        ToggleRow { key: "enable_punctuation_assist"; label: "Punctuation assistance" }
        ToggleRow { key: "enable_auto_space_after_sentence"; label: "Space after . ! ?" }
    }

    // --- Environment -------------------------------------------------------
    Card {
        padding: 14
        RowLayout {
            Layout.fillWidth: true
            spacing: 28
            Repeater {
                model: [
                    { k: "Language", v: String(ov.active_region || "").replace("_", "-") },
                    { k: "Lexicon", v: Number(ov.lexicon_word_count || 0).toLocaleString(Qt.locale(), "f", 0) + " words" },
                    { k: "Custom words", v: String(ov.custom_word_count || 0) },
                    { k: "Language data", v: "v" + String(ov.resource_version || "") }
                ]
                RowLayout {
                    spacing: 8
                    Eyebrow { label: modelData.k }
                    Text { text: modelData.v; color: Theme.ink; font.family: Theme.mono; font.pixelSize: Theme.fsSmall }
                }
            }
            Item { Layout.fillWidth: true }
            Pill { label: bridge.ipcConnected ? "connected" : "offline"; tone: bridge.ipcConnected ? "ok" : "proof" }
        }
    }
}
