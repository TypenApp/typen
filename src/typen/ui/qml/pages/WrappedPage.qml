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
    readonly property string shapeLabel: shape === "story" ? "Story" : "Square"
    readonly property string name: String(wrapped.name || "")

    // ------------------------------------------------------------- autoplay
    // Like a status update: each card plays for a few seconds, then the next one starts.
    readonly property int cardMs: String(current.id || "") === "recap" ? 7000 : 5000
    property real elapsed: 0
    property bool held: false
    property bool userPaused: false
    readonly property bool atEnd: cardList.length > 0 && cardIndex >= cardList.length - 1 && elapsed >= cardMs
    // Animated unless Windows animations are off; if a card cannot be animated it shows as a picture.
    readonly property bool animated: bridge.wrappedMotion && stage.attached && bridge.wrappedStage !== "failed"
    readonly property bool cardShown: animated ? bridge.wrappedStage === "ready" : cardImage.status === Image.Ready
    readonly property string stageKey: cardList.length > 0 ? year + "/" + String(current.id || "") + "/" + shape + "/" + name : ""
    property int lastIndex: -1
    property string lastDeck: ""
    // Before the show can start (the window is in the background), show the finished card.
    readonly property real stageMs: elapsed === 0 && !userPaused && !held && Qt.application.state !== Qt.ApplicationActive ? cardMs : elapsed
    readonly property bool playing: cardList.length > 0 && page.visible && Qt.application.state === Qt.ApplicationActive
                                    && !held && !userPaused && !atEnd && cardShown
                                    && !(page.Window.window && page.Window.window.showReveal === true)

    // ------------------------------------------------------------- jobs (save / copy / share)
    property string jobKind: ""
    property int jobDone: 0
    property int jobTotal: 0
    readonly property bool busy: bridge.wrappedBusy

    // ------------------------------------------------------------- next reveal (local time)
    property double nowMs: Date.now()
    readonly property double unlockMs: sealed.unlocks_at ? Date.parse(String(sealed.unlocks_at)) : NaN

    // The one menu behind both Save and Share: this card or the whole deck, as pictures or a video.
    component CardMenu: Menu {
        id: cardMenu
        property string shapeLabel: ""
        property bool videos: false
        signal cardPicked()
        signal deckPicked()
        signal videoPicked(bool deck)
        padding: 4
        background: Rectangle {
            implicitWidth: 240
            radius: Theme.radiusSm
            color: Theme.surface
            border.color: Theme.lineStrong
        }
        delegate: MenuItem {
            id: cardItem
            implicitHeight: Theme.controlHeight
            contentItem: Text {
                text: cardItem.text
                color: Theme.ink
                font.family: Theme.sans
                font.pixelSize: Theme.fsBody
                verticalAlignment: Text.AlignVCenter
            }
            background: Rectangle {
                radius: Theme.radiusSm
                color: cardItem.highlighted ? Theme.paper2 : "transparent"
            }
        }
        Action { text: "This card as a picture"; onTriggered: cardMenu.cardPicked() }
        Action { text: "Whole deck as pictures (" + cardMenu.shapeLabel + ")"; onTriggered: cardMenu.deckPicked() }
        Component.onCompleted: {
            if (!videos)
                return
            addAction(cardVideo)
            addAction(deckVideo)
        }
        property Action cardVideo: Action { text: "This card as a video"; onTriggered: cardMenu.videoPicked(false) }
        property Action deckVideo: Action { text: "Whole deck as a video (" + cardMenu.shapeLabel + ")"; onTriggered: cardMenu.videoPicked(true) }
    }

    function playStage() {
        if (!bridge.wrappedMotion || !stage.attached || !visible)
            return
        if (stageKey === "") {
            bridge.playWrappedCard(0, "", "", "", "", 0)
            return
        }
        var deck = year + "/" + shape + "/" + name
        var dir = deck === lastDeck && lastIndex >= 0 && lastIndex !== cardIndex ? (cardIndex > lastIndex ? 1 : -1) : 0
        lastIndex = cardIndex
        lastDeck = deck
        var next = cardIndex + 1 < cardList.length ? String(cardList[cardIndex + 1].id) : ""
        bridge.playWrappedCard(year, String(current.id || ""), shape, name, next, dir)
        stage.serial = bridge.seekWrappedCard(stageMs)
    }
    onStageKeyChanged: playStage()
    onStageMsChanged: {
        // About 30 frames a second is plenty for the cards.
        if (animated && (stageMs < stage.shownMs || stageMs - stage.shownMs >= 30 || stageMs >= cardMs)) {
            stage.shownMs = stageMs
            stage.serial = bridge.seekWrappedCard(stageMs)
        }
    }
    onCardShownChanged: if (animated && cardShown) stage.serial = bridge.seekWrappedCard(stageMs)

    function cardSource(i) {
        if (i < 0 || i >= cardList.length)
            return ""
        return "image://wrapped/" + year + "/" + String(cardList[i].id) + "/" + shape + "?n=" + encodeURIComponent(name)
    }

    function go(i) {
        if (cardList.length === 0)
            return
        var target = Math.max(0, Math.min(cardList.length - 1, i))
        var replay = target === cardIndex
        cardIndex = target
        elapsed = 0
        if (replay)
            playStage()
    }

    function step(delta) {
        if (delta > 0 && cardIndex >= cardList.length - 1) {
            elapsed = cardMs
            return
        }
        go(cardIndex + delta)
    }

    function togglePause() {
        if (atEnd) {
            userPaused = false
            go(0)
            return
        }
        userPaused = !userPaused
    }

    function plural(n, word) {
        return n + " " + word + (n === 1 ? "" : "s")
    }

    function countdown(ms) {
        if (!(ms > 0))
            return "any moment now"
        var mins = Math.floor(ms / 60000)
        var days = Math.floor(mins / 1440)
        var hours = Math.floor((mins % 1440) / 60)
        if (days > 0)
            return "in " + plural(days, "day") + (hours > 0 ? ", " + plural(hours, "hour") : "")
        if (hours > 0)
            return "in " + plural(hours, "hour") + (mins % 60 > 0 ? ", " + plural(mins % 60, "minute") : "")
        return "in " + plural(Math.max(1, mins), "minute")
    }

    readonly property string nextWrapped: {
        if (isNaN(unlockMs))
            return ""
        var when = new Date(unlockMs)
        return "Next Wrapped: " + when.toLocaleDateString(Qt.locale(), "dddd d MMMM yyyy") + " at "
            + when.toLocaleTimeString(Qt.locale(), Locale.ShortFormat) + " your time, " + countdown(unlockMs - nowMs) + "."
    }

    function jobLabel() {
        if (jobKind === "save")
            if (jobTotal === 1)
                return "Saving the card…"
            return jobTotal > 0 ? "Saving " + jobDone + " of " + jobTotal + " images…" : "Getting ready to save…"
        if (jobKind === "saveVideo" || jobKind === "shareVideo") {
            var pct = jobTotal > 0 ? " " + Math.round(100 * jobDone / jobTotal) + "%" : ""
            return (jobKind === "saveVideo" ? "Making the video…" : "Making the video to share…") + pct
        }
        if (jobKind === "share")
            return jobTotal > 1 ? "Preparing " + jobDone + " of " + jobTotal + " images to share…" : "Preparing the card to share…"
        return "Copying the card…"
    }

    onYearChanged: go(0)
    onShapeChanged: elapsed = 0
    onVisibleChanged: {
        if (visible) {
            viewer.forceActiveFocus()
            playStage()
            return
        }
        // Coming back to Wrapped starts the show from the first card again.
        userPaused = false
        held = false
        lastIndex = -1
        go(0)
    }

    FrameAnimation {
        running: page.playing
        onTriggered: {
            page.elapsed += Math.min(100, frameTime * 1000)
            if (page.elapsed >= page.cardMs) {
                if (page.cardIndex < page.cardList.length - 1)
                    page.go(page.cardIndex + 1)
                else
                    page.elapsed = page.cardMs
            }
        }
    }

    Timer {
        interval: 30000
        repeat: true
        running: page.visible
        triggeredOnStart: true
        onTriggered: page.nowMs = Date.now()
    }

    Connections {
        target: bridge
        function onWrappedJobProgress(kind, done, total) {
            page.jobKind = kind
            page.jobDone = done
            page.jobTotal = total
        }
        function onWrappedJobFinished(kind, ok, detail) {
            if ((kind === "save" || kind === "saveVideo") && ok)
                page.lastFolder = detail
            page.jobDone = 0
            page.jobTotal = 0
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
        SectionTitle { title: "Nothing to show yet"; description: "Typen Wrapped opens on the Monday of New Year's Eve week and stays until the end of January." }
        Body { visible: page.nextWrapped !== ""; text: page.nextWrapped }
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
        spacing: 14

        FocusScope {
            id: viewer
            Layout.alignment: Qt.AlignHCenter
            implicitWidth: frame.width
            implicitHeight: segments.height + 10 + frame.height
            focus: true
            activeFocusOnTab: true
            Keys.onLeftPressed: page.step(-1)
            Keys.onRightPressed: page.step(1)
            Keys.onSpacePressed: page.togglePause()

            Row {
                id: segments
                width: frame.width
                height: 4
                spacing: 3
                Repeater {
                    model: page.cardList.length
                    Rectangle {
                        required property int index
                        width: (segments.width - segments.spacing * (page.cardList.length - 1)) / Math.max(1, page.cardList.length)
                        height: segments.height
                        radius: 2
                        color: Theme.line
                        Rectangle {
                            height: parent.height
                            radius: parent.radius
                            color: Theme.proof
                            width: parent.width * (index < page.cardIndex ? 1
                                   : index > page.cardIndex ? 0 : Math.min(1, page.elapsed / page.cardMs))
                        }
                    }
                }
            }

            Rectangle {
                id: frame
                y: segments.height + 10
                width: page.shape === "story" ? 300 : 440
                height: page.shape === "story" ? 533 : 440
                radius: 6
                color: Theme.paper2
                border.color: viewer.activeFocus ? Theme.lineStrong : Theme.line

                // `shownImage` keeps the last ready card on screen while `cardImage` loads the next.
                Image {
                    id: shownImage
                    anchors.fill: parent
                    anchors.margins: 1
                    visible: !page.animated
                    fillMode: Image.PreserveAspectFit
                    asynchronous: true
                    smooth: true
                    mipmap: true
                }
                Image {
                    id: cardImage
                    anchors.fill: parent
                    anchors.margins: 1
                    fillMode: Image.PreserveAspectFit
                    asynchronous: true
                    smooth: true
                    mipmap: true
                    visible: !page.animated && status === Image.Ready
                    source: page.animated ? "" : page.cardSource(page.cardIndex)
                    onStatusChanged: if (status === Image.Ready) shownImage.source = source
                }
                Image {
                    visible: false
                    asynchronous: true
                    source: page.animated ? "" : page.cardSource(page.cardIndex + 1)
                }
                Image {
                    id: stage
                    anchors.fill: parent
                    anchors.margins: 1
                    visible: page.animated
                    fillMode: Image.PreserveAspectFit
                    cache: false
                    smooth: true
                    mipmap: true
                    property bool attached: false
                    property int serial: 0
                    property real shownMs: 0
                    source: serial > 0 ? "image://wrappedstage/" + serial : ""
                    Component.onCompleted: {
                        if (bridge.wrappedMotion)
                            attached = bridge.attachWrappedStage()
                        page.playStage()
                    }
                }

                BusyIndicator {
                    anchors.centerIn: parent
                    running: !page.cardShown
                    visible: running
                }

                Rectangle {
                    visible: page.userPaused && !page.atEnd
                    anchors.top: parent.top
                    anchors.right: parent.right
                    anchors.margins: 10
                    width: pausedText.implicitWidth + 18
                    height: 24
                    radius: 12
                    color: Theme.ink
                    opacity: 0.85
                    Text {
                        id: pausedText
                        anchors.centerIn: parent
                        text: "Paused"
                        color: Theme.paper
                        font.family: Theme.sans
                        font.pixelSize: Theme.fsSmall
                        font.weight: Font.DemiBold
                    }
                }

                // Right two-thirds: next card. Left third: previous. Hold anywhere: pause.
                MouseArea {
                    anchors.fill: parent
                    property bool wasHeld: false
                    pressAndHoldInterval: 250
                    cursorShape: Qt.PointingHandCursor
                    onPressed: { wasHeld = false; viewer.forceActiveFocus() }
                    onPressAndHold: { wasHeld = true; page.held = true }
                    onReleased: function (mouse) {
                        page.held = false
                        if (!wasHeld)
                            page.step(mouse.x < width / 3 ? -1 : 1)
                    }
                    onCanceled: page.held = false
                }
            }
        }

        Body {
            Layout.alignment: Qt.AlignHCenter
            Layout.fillWidth: false
            horizontalAlignment: Text.AlignHCenter
            font.pixelSize: Theme.fsSmall
            text: page.atEnd ? (page.name !== "" ? "That's your year, " + page.name + ". " : "That's your year. ") + "Press Space to watch it again."
                             : "Click the right side for the next card, the left side to go back, and hold to pause. Arrow keys and Space work too."
        }

        RowLayout {
            Layout.fillWidth: true
            spacing: 8
            PrimaryButton {
                id: saveButton
                text: "Save…"
                enabled: !page.busy
                onClicked: saveMenu.open()
                CardMenu {
                    id: saveMenu
                    y: saveButton.height + 4
                    shapeLabel: page.shapeLabel
                    videos: bridge.wrappedVideoAvailable
                    onCardPicked: if (bridge.saveWrappedCard(page.year, String(page.current.id || ""), page.shape)) page.jobKind = "save"
                    onDeckPicked: if (bridge.saveWrappedDeck(page.year, page.shape)) page.jobKind = "save"
                    onVideoPicked: function (deck) {
                        if (bridge.saveWrappedVideo(page.year, deck ? "" : String(page.current.id || ""), page.shape)) page.jobKind = "saveVideo"
                    }
                }
            }
            SecondaryButton {
                text: "Copy this card"
                enabled: !page.busy
                onClicked: if (bridge.copyWrappedCard(page.year, String(page.current.id || ""), page.shape)) page.jobKind = "copy"
            }
            SecondaryButton {
                id: shareButton
                text: "Share…"
                enabled: !page.busy
                onClicked: shareMenu.open()
                CardMenu {
                    id: shareMenu
                    y: shareButton.height + 4
                    shapeLabel: page.shapeLabel
                    videos: bridge.wrappedVideoAvailable
                    onCardPicked: if (bridge.shareWrappedCard(page.year, String(page.current.id || ""), page.shape)) page.jobKind = "share"
                    onDeckPicked: if (bridge.shareWrappedDeck(page.year, page.shape)) page.jobKind = "share"
                    onVideoPicked: function (deck) {
                        if (bridge.shareWrappedVideo(page.year, deck ? "" : String(page.current.id || ""), page.shape)) page.jobKind = "shareVideo"
                    }
                }
            }
            Text {
                Layout.fillWidth: true
                Layout.leftMargin: 8
                visible: page.lastFolder !== "" && !page.busy
                text: page.lastFolder
                elide: Text.ElideMiddle
                horizontalAlignment: Text.AlignRight
                color: Theme.inkMuted
                font.family: Theme.mono
                font.pixelSize: 11
            }
            Item { Layout.fillWidth: true; visible: page.lastFolder === "" || page.busy }
        }

        ColumnLayout {
            visible: page.busy
            Layout.fillWidth: true
            spacing: 6
            Body { text: page.jobLabel(); muted: false }
            Rectangle {
                Layout.fillWidth: true
                implicitHeight: 6
                radius: 3
                color: Theme.line
                Rectangle {
                    height: parent.height
                    radius: parent.radius
                    color: Theme.proof
                    width: parent.width * (page.jobTotal > 0 ? page.jobDone / page.jobTotal : 0)
                    Behavior on width { NumberAnimation { duration: 120 } }
                }
            }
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
        Body { text: "The year still being collected stays sealed, even from you, until its reveal at the start of the Monday of New Year's Eve week (midnight UTC). Past years can be revisited here and exported. No part of Typen can delete or change Wrapped; uninstalling Typen is the only thing that erases it, and it asks first." }
        Body { visible: page.nextWrapped !== ""; text: page.nextWrapped; muted: false }
        SettingRow {
            label: "What Typen calls you"
            description: "Shown on the first card, the persona card and the recap, so it travels with any card you share. Leave it empty to stay nameless."
            Field {
                id: nameField
                width: 220
                maximumLength: 24
                placeholderText: "Your name or nickname"
                text: String(bridge.settings.user_nickname || "")
                onEditingFinished: {
                    var v = text.trim()
                    if (v !== String(bridge.settings.user_nickname || ""))
                        bridge.setSettings(JSON.stringify({ user_nickname: v, nickname_asked: true }))
                }
            }
        }
        ToggleRow {
            key: "wrapped_enabled"
            label: "Keep counting for Wrapped"
            description: "Turning this off only pauses counting. Nothing already recorded is removed."
        }
    }
}
