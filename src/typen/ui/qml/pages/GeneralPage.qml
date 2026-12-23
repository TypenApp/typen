import QtQuick
import QtQuick.Controls
import QtQuick.Layouts
import Typen

Page {
    id: page
    readonly property var gen: bridge.general

    PageHeader {
        number: "02"
        title: "General"
        lead: "How Typen behaves as an app: startup, shortcuts, the Esc switch, notifications and privacy."
    }

    Card {
        SectionTitle { title: "Startup" }
        ToggleRow { key: "launch_at_login"; label: "Launch at login"; description: "Start Typen when you sign in to Windows." }
        ToggleRow { key: "start_paused"; label: "Start paused"; description: "Come up listening but not correcting until you resume." }
        ToggleRow { key: "show_tray_icon"; label: "Show the tray icon"; description: "The icon blinks red on each correction and is the quickest way to pause." }
    }

    Card {
        SectionTitle { title: "Shortcuts"; description: "Click a field, then press the new combination. Esc cancels." }
        SettingRow { label: "Pause or resume"; HotkeyField { key: "pause_hotkey" } }
        SettingRow { label: "Open Typen"; HotkeyField { key: "settings_hotkey" } }
        SettingRow { label: "Read aloud"; HotkeyField { key: "read_aloud_hotkey" } }
    }

    Card {
        id: speechCard
        readonly property var sp: bridge.speech || ({})
        readonly property var kokoro: sp.kokoro || ({})
        readonly property bool online: sp.daemon_online === true
        readonly property string kState: String(kokoro.state || "not_installed")
        readonly property var favourites: String(bridge.settings.tts_favourite_voices === undefined ? "af_sarah,am_puck,bf_isabella,bm_daniel" : bridge.settings.tts_favourite_voices).split(",").map(function (s) { return s.trim() }).filter(function (s) { return s.length > 0 })
        function voiceRow(id) {
            var rows = speechCard.sp.voices || []
            for (var i = 0; i < rows.length; i++) if (rows[i].id === id) return rows[i]
            return null
        }
        function toggleFavourite(row) {
            var favs = speechCard.favourites.slice()
            var at = favs.indexOf(row.id)
            if (at >= 0) favs.splice(at, 1)
            else {
                favs.push(row.id)
                if (row.installed !== true && row.state !== "downloading")
                    bridge.call("install_speech_voice_file", JSON.stringify({ voice_id: row.id }))
            }
            bridge.setSetting("tts_favourite_voices", favs.join(","))
        }
        readonly property bool anyVoiceBusy: (sp.voices || []).some(function (v) { return v.state === "downloading" }) || (sp.more_voices && sp.more_voices.state === "loading")

        Timer {
            interval: 1000; repeat: true
            running: speechCard.kState === "downloading" || speechCard.sp.speaking === true || speechCard.anyVoiceBusy
            onTriggered: bridge.refresh()
        }

        SectionTitle {
            title: "Read aloud"
            description: "Select text in any app and press the shortcut to hear it; with nothing selected Typen reads the whole field. Press it again, or Esc, to stop. Everything is spoken on this computer. Where an app does not share its selection (web pages, PDFs), Typen briefly copies it and puts your clipboard back; clipboard history (Win+V) may still record the copy, and apps that block copying cannot be read."
        }

        RowLayout {
            Layout.fillWidth: true
            spacing: 12
            ColumnLayout {
                Layout.fillWidth: true
                spacing: 2
                Text {
                    text: String(speechCard.kokoro.title || "Kokoro natural voice")
                    color: Theme.ink
                    font.family: Theme.display
                    font.pixelSize: Theme.fsBody
                    font.weight: Font.DemiBold
                }
                Body {
                    text: String(speechCard.kokoro.description || "")
                    font.pixelSize: Theme.fsSmall
                    wrapMode: Text.WordWrap
                    Layout.fillWidth: true
                }
                Body {
                    text: (speechCard.kokoro.size_mb ? speechCard.kokoro.size_mb + " MB  ·  " : "") + String(speechCard.kokoro.license || "")
                    font.family: Theme.mono
                    font.pixelSize: 11
                }
            }
            Pill {
                label: speechCard.kState === "installed" ? (speechCard.kokoro.runtime ? "ready" : "downloaded, runtime missing")
                    : speechCard.kState === "downloading" ? "downloading " + Math.round((speechCard.kokoro.progress || 0) * 100) + "%"
                    : speechCard.kState === "failed" ? "failed"
                    : "not downloaded"
                tone: speechCard.kState === "installed" && speechCard.kokoro.runtime ? "ok" : (speechCard.kState === "failed" ? "proof" : "muted")
            }
            SecondaryButton {
                visible: speechCard.kState === "not_installed" || speechCard.kState === "failed"
                enabled: speechCard.online
                text: "Download"
                onClicked: bridge.call("install_speech_voice", "{}")
            }
            GhostButton {
                visible: speechCard.kState === "downloading"
                text: "Cancel"
                onClicked: bridge.call("cancel_speech_voice_install", "{}")
            }
            GhostButton {
                visible: speechCard.kState === "installed"
                text: "Remove"
                onClicked: bridge.call("remove_speech_voice", "{}")
            }
        }
        Rectangle {
            visible: speechCard.kState === "downloading"
            Layout.fillWidth: true
            height: 4
            radius: 2
            color: Theme.paper2
            Rectangle {
                width: parent.width * Math.max(0, Math.min(1, speechCard.kokoro.progress || 0))
                height: parent.height
                radius: 2
                color: Theme.proof
            }
        }
        Body {
            visible: speechCard.kState === "installed" && speechCard.kokoro.runtime === false
            text: speechCard.kokoro.packaged
                ? "This copy of Typen doesn't include the natural-voice runtime, so it uses your system voice. Updating Typen adds it."
                : "The natural voice needs the optional speech runtime (pip install \"typen[speech]\"). Until then Typen uses your system voice."
            color: Theme.proof
            font.pixelSize: Theme.fsSmall
            wrapMode: Text.WordWrap
            Layout.fillWidth: true
        }
        Body {
            visible: String(speechCard.kokoro.error || speechCard.sp.last_error || "") !== ""
            text: String(speechCard.kokoro.error || speechCard.sp.last_error || "")
            color: Theme.proof
            font.pixelSize: Theme.fsSmall
            wrapMode: Text.WordWrap
            Layout.fillWidth: true
        }

        Divider {}
        ChoiceRow {
            key: "tts_engine"; label: "Voice engine"
            description: speechCard.sp.engine_in_use === "kokoro" ? "Speaking with the Kokoro voice."
                : speechCard.sp.engine_in_use === "system" ? "Speaking with your system voice."
                : "No voice is available yet."
            options: [{ value: "auto", label: "Auto" }, { value: "kokoro", label: "Kokoro" }, { value: "system", label: "System" }]
        }
        SettingRow {
            label: "Voice"
            description: speechCard.kState === "installed"
                ? "Auto matches your English variant (British or American). Your favourite voices are shown here; star voices under All voices to change them."
                : "Download the natural voice to choose between these."
            Flow {
                spacing: 6
                width: 440
                Repeater {
                    model: [{ id: "auto", label: "Auto", name: "Auto", installed: true }].concat(
                        speechCard.favourites.map(function (id) { return speechCard.voiceRow(id) }).filter(function (v) { return v !== null }))
                    SecondaryButton {
                        text: String(modelData.name || modelData.label) + (modelData.lang ? (modelData.lang === "en-gb" ? " · UK" : " · US") + (modelData.gender === "male" ? " · M" : " · F") : "")
                            + (modelData.state === "downloading" ? " …" : "")
                        active: String(bridge.settings.tts_voice || "auto") === String(modelData.id)
                        enabled: modelData.id === "auto" || modelData.installed === true || (speechCard.online && modelData.state !== "downloading")
                        onClicked: {
                            if (modelData.id !== "auto" && modelData.installed !== true)
                                bridge.call("install_speech_voice_file", JSON.stringify({ voice_id: modelData.id }))
                            bridge.setSetting("tts_voice", modelData.id)
                        }
                    }
                }
            }
        }
        ColumnLayout {
            id: moreVoices
            visible: speechCard.kState === "installed"
            Layout.fillWidth: true
            spacing: 6
            property bool open: false
            readonly property var extras: speechCard.sp.voices || []
            RowLayout {
                Layout.fillWidth: true
                spacing: 8
                ColumnLayout {
                    Layout.fillWidth: true
                    spacing: 2
                    Text {
                        text: "All voices"
                        color: Theme.ink
                        font.family: Theme.display
                        font.pixelSize: Theme.fsBody
                        font.weight: Font.DemiBold
                    }
                    Body {
                        text: "Every British and American voice Kokoro offers. Star one to show it next to Auto; each is a small download (about half a megabyte)."
                        font.pixelSize: Theme.fsSmall
                        wrapMode: Text.WordWrap
                        Layout.fillWidth: true
                    }
                }
                SecondaryButton {
                    text: moreVoices.open ? "Hide" : "Browse"
                    enabled: speechCard.online
                    onClicked: {
                        moreVoices.open = !moreVoices.open
                        if (moreVoices.open) bridge.call("refresh_speech_voices", "{}")
                    }
                }
            }
            Body {
                visible: moreVoices.open && speechCard.sp.more_voices && speechCard.sp.more_voices.state === "loading"
                text: "Loading the voice list…"
                font.pixelSize: Theme.fsSmall
            }
            Body {
                visible: moreVoices.open && speechCard.sp.more_voices && speechCard.sp.more_voices.state === "failed"
                text: "Couldn't load the voice list (" + String(speechCard.sp.more_voices ? speechCard.sp.more_voices.error : "") + "). Voices you have already downloaded still work."
                color: Theme.proof
                font.pixelSize: Theme.fsSmall
                wrapMode: Text.WordWrap
                Layout.fillWidth: true
            }
            Repeater {
                model: moreVoices.open ? moreVoices.extras : []
                RowLayout {
                    Layout.fillWidth: true
                    spacing: 8
                    Text {
                        Layout.fillWidth: true
                        text: String(modelData.name) + (modelData.lang === "en-gb" ? " · UK" : " · US") + (modelData.gender === "male" ? " · male" : " · female")
                        color: Theme.ink
                        font.family: Theme.sans
                        font.pixelSize: Theme.fsBody
                    }
                    Body {
                        visible: modelData.state === "failed"
                        text: "failed"
                        color: Theme.proof
                        font.pixelSize: Theme.fsSmall
                    }
                    Body {
                        visible: modelData.state === "downloading"
                        text: "downloading…"
                        font.pixelSize: Theme.fsSmall
                    }
                    GhostButton {
                        text: speechCard.favourites.indexOf(modelData.id) >= 0 ? "\u2605" : "\u2606"
                        enabled: speechCard.favourites.indexOf(modelData.id) >= 0 || speechCard.online || modelData.installed === true
                        onClicked: speechCard.toggleFavourite(modelData)
                    }
                    GhostButton {
                        visible: modelData.installed === true
                        enabled: speechCard.online
                        text: speechCard.sp.speaking ? "Stop" : "Preview"
                        onClicked: bridge.call("preview_speech_voice", JSON.stringify({ voice_id: modelData.id }))
                    }
                    SecondaryButton {
                        visible: modelData.installed === true
                        text: String(bridge.settings.tts_voice || "auto") === String(modelData.id) ? "Selected" : "Use"
                        active: String(bridge.settings.tts_voice || "auto") === String(modelData.id)
                        onClicked: bridge.setSetting("tts_voice", modelData.id)
                    }
                    GhostButton {
                        visible: modelData.installed === true && modelData.starter !== true
                        text: "Remove"
                        onClicked: bridge.call("remove_speech_voice_file", JSON.stringify({ voice_id: modelData.id }))
                    }
                    SecondaryButton {
                        visible: modelData.state === "available" || modelData.state === "failed"
                        enabled: speechCard.online
                        text: "Download"
                        onClicked: bridge.call("install_speech_voice_file", JSON.stringify({ voice_id: modelData.id }))
                    }
                }
            }
        }        SliderRow {
            key: "tts_speed"; label: "Speed"; from: 0.5; to: 2.0; step: 0.1
            formatter: function (v) { return v.toFixed(1) + "×" }
        }
        RowLayout {
            Layout.fillWidth: true
            spacing: 8
            SecondaryButton {
                enabled: speechCard.online
                text: speechCard.sp.speaking ? "Stop" : "Test voice"
                onClicked: bridge.call("speech_toggle_preview", "{}")
            }
            Body {
                visible: !speechCard.online
                text: "Start Typen to try the voice."
                font.pixelSize: Theme.fsSmall
            }
        }
    }

    Card {
        SectionTitle {
            title: "Esc switch"
            description: "Holding Esc is the panic button that always works, even when a shortcut is taken by another app."
        }
        ToggleRow { key: "panic_hotkey_enabled"; label: "Hold Esc to pause"; enabled: gen.panic_hotkey_supported !== false }
        SliderRow {
            key: "panic_hold_seconds"; label: "Hold for"; from: 5; to: 60; step: 1; suffix: " s"
            enabled: bridge.settings.panic_hotkey_enabled === true
            description: "Long enough that a few quick Escs in a game or editor never trip it."
        }
        ToggleRow {
            key: "panic_toggles_resume"; label: "Holding Esc also resumes"; indent: true
            enabled: bridge.settings.panic_hotkey_enabled === true
        }
        Body {
            visible: gen.panic_hotkey_supported === false
            text: "The Esc switch is not available on this platform."
            color: Theme.proof
        }
    }

    Card {
        SectionTitle { title: "Notifications"; description: "Each one can be turned off on its own." }
        ToggleRow { key: "tray_pulse_on_correction"; label: "Blink the tray icon on each correction" }
        ToggleRow { key: "notify_first_correction"; label: "Confirm the very first correction with a toast" }
        ToggleRow { key: "notify_pause_resume"; label: "Toast when paused or resumed" }
        ToggleRow { key: "notify_suggested_word"; label: "Toast when a word becomes a dictionary suggestion" }
    }

    Card {
        SectionTitle { title: "Appearance" }
        ChoiceRow {
            key: "ui_theme"; label: "Theme"
            options: [{ value: "system", label: "Follow system" }, { value: "light", label: "Light" }, { value: "dark", label: "Dark" }]
        }
    }

    Card {
        SectionTitle { title: "Privacy"; description: "Typen works entirely on this computer. Your sentences are never stored or sent anywhere." }
        Body { text: "Typen Wrapped keeps encrypted counts of dictionary words and habits for your year-end recap. It is read-only: nothing here can erase or edit it, and it is not touched by the button below." }
        ToggleRow { key: "insights_enabled"; label: "Keep typing insights"; description: "Aggregate counters only: corrections made, keystrokes saved." }
        ChoiceRow {
            key: "insights_retention_days"; label: "Keep insights for"; indent: true
            enabled: bridge.settings.insights_enabled === true
            options: [{ value: "0", label: "This session" }, { value: "7", label: "7 days" }, { value: "30", label: "30 days" }]
        }
        ChoiceRow {
            key: "log_level"; label: "Log level"
            description: "Verbose logs help with bug reports; they still never contain typed text."
            options: [{ value: "off", label: "Off" }, { value: "errors", label: "Errors" }, { value: "verbose", label: "Verbose" }]
        }
        Divider {}
        RowLayout {
            Layout.fillWidth: true
            spacing: 8
            SecondaryButton { text: "Open data folder"; onClicked: bridge.openDataFolder() }
            Item { Layout.fillWidth: true }
            PrimaryButton {
                danger: true
                text: wipeConfirm.visible ? "Yes, erase everything" : "Erase all local data"
                onClicked: {
                    if (wipeConfirm.visible) { bridge.call("privacy_wipe", "{}"); wipeConfirm.visible = false }
                    else wipeConfirm.visible = true
                }
            }
            GhostButton { id: wipeConfirm; visible: false; text: "Cancel"; onClicked: visible = false }
        }
        Body {
            visible: wipeConfirm.visible
            text: "This removes your custom dictionary, suggestions, profiles, snippets, insights and every setting. It cannot be undone. Typen Wrapped is kept."
            color: Theme.proof
        }
    }

    Card {
        SectionTitle { title: "Updates" }
        ToggleRow { key: "updates_check_on_launch"; label: "Check for updates on launch" }
        ToggleRow { key: "updates_auto_language_data"; label: "Download language data automatically"; description: "Word lists and typo tables, signed and verified before use." }
        ChoiceRow {
            key: "update_channel"; label: "Channel"
            options: [{ value: "stable", label: "Stable" }, { value: "beta", label: "Beta" }]
        }
    }
}
