import QtQuick
import QtQuick.Controls
import QtQuick.Layouts
import Typen

// Typen Wrapped. Read-only by design: view, flip through, export. There is deliberately no
// delete, reset or edit control on this page (or anywhere else in the app).
Page {
    id: page
    readonly property var wrapped: bridge.wrapped
    property int pickedYear: 0
    property int cardIndex: 0
    property string shape: "story"
    property string lastFolder: ""

    readonly property int year: pickedYear > 0 ? pickedYear : Number(wrapped.default_year || 0)
    readonly property var cardList: (wrapped.cards && wrapped.cards[String(year)]) ? wrapped.cards[String(year)] : []
    readonly property var report: (wrapped.reports && wrapped.reports[String(year)]) ? wrapped.reports[String(year)] : ({})
    readonly property var yearList: wrapped.years || []
    readonly property var vocab: report.vocabulary || ({})
    readonly property var sealed: wrapped.sealed || ({})
    readonly property var current: cardList.length > 0 ? cardList[Math.min(cardIndex, cardList.length - 1)] : ({})

    onYearChanged: cardIndex = 0

    function exportAll() {
        var raw = bridge.call("export_wrapped_cards", JSON.stringify({ year: year }))
        var res = JSON.parse(raw)
        if (res.ok) {
            page.lastFolder = res.result.directory
            bridge.openFolder(res.result.directory)
        }
    }

    PageHeader {
        number: "12"
        title: "Wrapped"
        lead: "Your year in words, drawn only from counts. Read-only: you can view and share it, never edit it."
    }

    // ------------------------------------------------------------- empty
    Card {
        visible: yearList.length === 0
        SectionTitle { title: "Nothing to show yet"; description: "Typen Wrapped opens at the start of New Year's Eve week and stays until the end of January." }
        Body { text: "Your next recap unlocks " + String(sealed.label || "") + "." }
    }

    // ------------------------------------------------------------- years
    Card {
        visible: yearList.length > 0
        RowLayout {
            Layout.fillWidth: true
            spacing: 12
            Eyebrow { label: "Year" }
            Choice {
                options: yearList.map(function (y) { return { value: y.year, label: String(y.year) } })
                value: page.year
                onPicked: function (v) { page.pickedYear = Number(v) }
            }
            Item { Layout.fillWidth: true }
            Choice {
                options: [{ value: "story", label: "Story" }, { value: "square", label: "Square" }]
                value: page.shape
                onPicked: function (v) { page.shape = String(v) }
            }
        }
    }

    // ------------------------------------------------------------- story viewer
    Card {
        visible: cardList.length > 0
        spacing: 16
        RowLayout {
            Layout.fillWidth: true
            spacing: 16
            GhostButton {
                text: "‹"
                enabled: page.cardIndex > 0
                onClicked: page.cardIndex = Math.max(0, page.cardIndex - 1)
                Layout.alignment: Qt.AlignVCenter
            }
            Item { Layout.fillWidth: true }
            WrappedCard {
                width: page.shape === "story" ? 270 : 360
                spec: page.current
                shape: page.shape
                Layout.alignment: Qt.AlignHCenter
            }
            Item { Layout.fillWidth: true }
            GhostButton {
                text: "›"
                enabled: page.cardIndex < page.cardList.length - 1
                onClicked: page.cardIndex = Math.min(page.cardList.length - 1, page.cardIndex + 1)
                Layout.alignment: Qt.AlignVCenter
            }
        }
        RowLayout {
            Layout.alignment: Qt.AlignHCenter
            spacing: 6
            Repeater {
                model: page.cardList.length
                Rectangle {
                    width: index === page.cardIndex ? 18 : 6
                    height: 6
                    radius: 3
                    color: index === page.cardIndex ? Theme.proof : Theme.lineStrong
                    Behavior on width { NumberAnimation { duration: 120 } }
                    TapHandler { onTapped: page.cardIndex = index }
                }
            }
        }
        RowLayout {
            Layout.fillWidth: true
            spacing: 8
            PrimaryButton { text: "Save all images"; onClicked: page.exportAll() }
            SecondaryButton {
                text: "Copy this card"
                onClicked: bridge.copyWrappedCard(page.year, String(page.current.id || ""), page.shape)
            }
            Item { Layout.fillWidth: true }
            Body { visible: page.lastFolder !== ""; text: page.lastFolder; font.family: Theme.mono; font.pixelSize: 11; Layout.fillWidth: false }
        }
    }

    // ------------------------------------------------------------- numbers
    Card {
        visible: !!report.total_words
        SectionTitle { title: String(year) + " in numbers" }
        GridLayout {
            Layout.fillWidth: true
            columns: 4
            columnSpacing: 28
            rowSpacing: 18
            Stat { label: "Words"; value: Number(report.total_words || 0).toLocaleString(Qt.locale(), "f", 0) }
            Stat { label: "Different words"; value: Number(report.unique_words || 0).toLocaleString(Qt.locale(), "f", 0) }
            Stat { label: "Avg WPM"; value: report.wpm_avg ? String(Math.round(report.wpm_avg)) : "n/a" }
            Stat { label: "Accuracy"; value: report.accuracy_pct !== undefined && report.accuracy_pct !== null ? Number(report.accuracy_pct).toFixed(1) + "%" : "n/a" }
            Stat { visible: !!vocab.ready; label: "Vocabulary age"; value: String(vocab.age || ""); highlight: true }
            Stat { label: "Active days"; value: String(report.active_days || 0) }
            Stat { label: "Longest streak"; value: String(report.longest_streak || 0) }
            Stat { label: "Snippets"; value: String(report.snippets_used || 0) }
        }
    }

    // ------------------------------------------------------------- how it works
    Card {
        SectionTitle { title: "How Wrapped works"; description: "Everything here is stored on this computer and nowhere else." }
        Body { text: "Typen counts words and habits, never sentences or word order: how often you use each dictionary word, when you type, and how often a fix was needed. Names, passwords and anything not in the dictionary are never recorded. It is encrypted on your disk and nothing is sent anywhere." }
        Body { text: "The year still being collected stays sealed, even from you, until its reveal (" + String(sealed.label || "") + "). Past years can be revisited here and exported. No part of Typen can delete or change Wrapped; uninstalling Typen is the only thing that erases it, and it asks first." }
        ToggleRow {
            key: "wrapped_enabled"
            label: "Keep counting for Wrapped"
            description: "Turning this off only pauses counting. Nothing already recorded is removed."
        }
    }
}
