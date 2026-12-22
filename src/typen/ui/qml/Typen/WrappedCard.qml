import QtQuick
import QtQuick.Layouts

// One Typen Wrapped story card, drawn from the same spec the PNG exporter renders
// (typen/wrapped/cards.py), so what you see here is what you share.
Rectangle {
    id: card
    property var spec: ({})
    property string shape: "story"   // "story" (9:16) | "square" (1:1)
    readonly property real k: width / 1080

    readonly property var tones: ({
        ink:   { bg: "#0a0a0a", fg: "#ffffff", accent: "#e5341a", muted: "#a6a6a6" },
        proof: { bg: "#e5341a", fg: "#ffffff", accent: "#ffffff", muted: "#ffd6ce" },
        paper: { bg: "#ffffff", fg: "#0a0a0a", accent: "#e5341a", muted: "#595959" }
    })
    readonly property var tone: tones[spec.tone] || tones.ink
    readonly property var rows: spec.list || []
    readonly property var bars: spec.bars || []
    readonly property bool drawnBig: !!(spec.keycaps || spec.tiles || spec.calendar)
    readonly property var tilePoints: ({
        a: 1, e: 1, i: 1, l: 1, n: 1, o: 1, r: 1, s: 1, t: 1, u: 1, d: 2, g: 2, b: 3, c: 3, m: 3, p: 3,
        f: 4, h: 4, v: 4, w: 4, y: 4, k: 5, j: 8, x: 8, q: 10, z: 10
    })

    height: shape === "story" ? width * 16 / 9 : width
    radius: 28 * k
    color: tone.bg
    clip: true

    // Background shape (same set as the PNG renderer), soft enough to read text over.
    Item {
        id: deco
        anchors.fill: parent
        readonly property string kind: String(spec.deco || "")
        readonly property real w: card.width
        readonly property real h: card.height
        opacity: 0.2
        Rectangle {
            visible: deco.kind === "circle"
            width: deco.w; height: width; radius: width / 2
            x: deco.w * 0.98 - width / 2; y: deco.h * 0.2 - height / 2
            color: card.tone.accent
        }
        Repeater {
            model: deco.kind === "rings" ? [0.22, 0.38, 0.54, 0.7] : []
            Rectangle {
                width: deco.w * modelData * 2; height: width; radius: width / 2
                x: deco.w * 0.95 - width / 2; y: deco.h * 0.86 - height / 2
                color: "transparent"
                border.color: card.tone.accent
                border.width: deco.w * (0.045 - index * 0.006)
            }
        }
        Grid {
            visible: deco.kind === "dots"
            columns: 7
            spacing: deco.w * 0.034
            x: deco.w * 0.587; y: deco.h - deco.w * 0.633
            Repeater {
                model: deco.kind === "dots" ? 42 : 0
                Rectangle { width: deco.w * 0.026; height: width; radius: width / 2; color: card.tone.accent }
            }
        }
        Rectangle {
            visible: deco.kind === "blob"
            x: -deco.w * 0.35; y: deco.h * 0.62; width: deco.w * 0.9; height: width; radius: width / 2
            color: card.tone.accent
        }
        Rectangle {
            visible: deco.kind === "blob"
            x: deco.w * 0.62; y: -deco.w * 0.25; width: deco.w * 0.58; height: width; radius: width / 2
            color: card.tone.accent
        }
        Repeater {
            model: deco.kind === "stripes" || deco.kind === "squiggle" ? 4 : 0
            Rectangle {
                width: deco.w * 0.09; height: deco.h
                x: deco.w * (0.55 + index * 0.19); y: deco.h * 0.45
                rotation: 40
                transformOrigin: Item.Top
                color: card.tone.accent
            }
        }
    }

    ColumnLayout {
        anchors.fill: parent
        anchors.margins: 80 * card.k
        spacing: 22 * card.k

        Text {
            text: String(spec.eyebrow || "").toUpperCase()
            color: card.tone.accent
            font.family: Theme.mono
            font.pixelSize: Math.max(8, 30 * card.k)
            font.letterSpacing: 4 * card.k
            font.weight: Font.Medium
            Layout.fillWidth: true
            elide: Text.ElideRight
        }

        Item { Layout.fillHeight: true }

        Text {
            visible: !!spec.headline
            text: String(spec.headline || "")
            color: card.tone.fg
            font.family: Theme.display
            font.pixelSize: Math.max(10, 72 * card.k)
            font.weight: Font.Bold
            font.letterSpacing: -1 * card.k
            wrapMode: Text.WordWrap
            Layout.fillWidth: true
        }

        // Keycaps: a number spelled out on keyboard keys.
        Row {
            visible: !!spec.keycaps
            spacing: 18 * card.k
            Repeater {
                model: spec.keycaps ? String(spec.big || "").split("") : []
                Item {
                    readonly property bool comma: modelData === ","
                    width: comma ? 30 * card.k : 150 * card.k
                    height: 176 * card.k
                    Text {
                        visible: parent.comma
                        anchors.bottom: parent.bottom
                        text: ","
                        color: card.tone.fg
                        font.family: Theme.display
                        font.pixelSize: Math.max(8, 80 * card.k)
                    }
                    Rectangle {
                        visible: !parent.comma
                        y: 14 * card.k; width: parent.width; height: 162 * card.k
                        radius: 24 * card.k; color: card.tone.muted
                    }
                    Rectangle {
                        visible: !parent.comma
                        width: parent.width; height: 162 * card.k
                        radius: 24 * card.k; color: card.tone.fg
                        Rectangle {
                            anchors.fill: parent; anchors.margins: 12 * card.k; anchors.bottomMargin: 24 * card.k
                            radius: 16 * card.k; color: "transparent"
                            border.color: card.tone.bg; border.width: Math.max(1, 4 * card.k)
                        }
                        Text {
                            anchors.centerIn: parent
                            text: modelData
                            color: card.tone.bg
                            font.family: Theme.display
                            font.pixelSize: Math.max(8, 96 * card.k)
                            font.weight: Font.Bold
                        }
                    }
                }
            }
        }

        // Letter tiles: the longest word, with Scrabble points.
        Flow {
            visible: !!spec.tiles
            Layout.fillWidth: true
            spacing: 16 * card.k
            Repeater {
                model: spec.tiles ? String(spec.big || "").split("") : []
                Item {
                    width: 128 * card.k; height: 142 * card.k
                    Rectangle { y: 12 * card.k; width: parent.width; height: 128 * card.k; radius: 14 * card.k; color: card.tone.accent }
                    Rectangle {
                        width: parent.width; height: 128 * card.k; radius: 14 * card.k; color: card.tone.fg
                        Text {
                            anchors.centerIn: parent
                            text: String(modelData).toUpperCase()
                            color: card.tone.bg
                            font.family: Theme.display
                            font.pixelSize: Math.max(8, 76 * card.k)
                            font.weight: Font.Bold
                        }
                        Text {
                            anchors.right: parent.right; anchors.bottom: parent.bottom
                            anchors.rightMargin: 14 * card.k; anchors.bottomMargin: 10 * card.k
                            text: String(card.tilePoints[String(modelData).toLowerCase()] || 0)
                            color: card.tone.bg
                            font.family: Theme.mono
                            font.pixelSize: Math.max(6, 24 * card.k)
                        }
                    }
                }
            }
        }

        // Desk calendar page for the biggest day ("14 Mar").
        Item {
            visible: !!spec.calendar
            width: 420 * card.k; height: 470 * card.k
            readonly property var parts: String(spec.big || "").split(" ")
            Rectangle { x: 10 * card.k; y: 36 * card.k; width: 420 * card.k; height: 430 * card.k; radius: 32 * card.k; color: card.tone.muted }
            Rectangle {
                y: 24 * card.k; width: 420 * card.k; height: 430 * card.k; radius: 32 * card.k; color: card.tone.fg; clip: true
                Rectangle {
                    width: parent.width; height: 112 * card.k; color: card.tone.accent
                    Text {
                        anchors.centerIn: parent
                        text: String(parent.parent.parent.parts[1] || "").toUpperCase()
                        color: card.tone.fg
                        font.family: Theme.display; font.pixelSize: Math.max(8, 62 * card.k); font.weight: Font.Bold
                    }
                }
                Text {
                    anchors.horizontalCenter: parent.horizontalCenter
                    y: 112 * card.k + (318 * card.k - height) / 2
                    text: String(parent.parent.parts[0] || "")
                    color: card.tone.bg
                    font.family: Theme.display; font.pixelSize: Math.max(10, 200 * card.k); font.weight: Font.Bold
                }
            }
        }

        // Bookshelf: one spine per novel (or story, or essay).
        Item {
            visible: (spec.books || 0) > 0
            Layout.fillWidth: true
            Layout.preferredHeight: 380 * card.k
            readonly property var heights: [0.92, 0.78, 1.0, 0.85, 0.7, 0.95, 0.82, 0.9, 0.74, 1.0, 0.88, 0.8, 0.96, 0.76]
            readonly property var colours: [card.tone.accent, card.tone.fg, card.tone.muted]
            Row {
                anchors.bottom: shelf.top
                spacing: 10 * card.k
                Repeater {
                    model: spec.books || 0
                    Rectangle {
                        width: 90 * card.k
                        height: 360 * card.k * parent.parent.heights[index % 14]
                        y: 360 * card.k - height
                        radius: 6 * card.k
                        color: parent.parent.colours[index % 3]
                        Rectangle { x: 6 * card.k; y: parent.height * 0.18; width: parent.width - 12 * card.k; height: 6 * card.k; color: card.tone.bg }
                        Rectangle { x: 6 * card.k; y: parent.height * 0.8; width: parent.width - 12 * card.k; height: 6 * card.k; color: card.tone.bg }
                    }
                }
            }
            Rectangle { id: shelf; anchors.bottom: parent.bottom; width: parent.width; height: 10 * card.k; color: card.tone.fg }
        }

        Text {
            visible: !!spec.big && !card.drawnBig
            text: String(spec.big || "")
            color: card.tone.fg
            font.family: Theme.display
            font.pixelSize: Math.max(12, 260 * card.k)
            font.weight: Font.Bold
            font.letterSpacing: -4 * card.k
            fontSizeMode: Text.Fit
            minimumPixelSize: Math.max(8, 70 * card.k)
            wrapMode: Text.WordWrap
            maximumLineCount: 2
            Layout.fillWidth: true
            Layout.preferredHeight: 300 * card.k
            verticalAlignment: Text.AlignVCenter
        }

        Text {
            visible: !!spec.sub
            text: String(spec.sub || "")
            color: card.tone.muted
            font.family: Theme.sans
            font.pixelSize: Math.max(8, 40 * card.k)
            wrapMode: Text.WordWrap
            lineHeight: 1.25
            Layout.fillWidth: true
        }

        ColumnLayout {
            visible: card.rows.length > 0
            Layout.fillWidth: true
            spacing: 14 * card.k
            Repeater {
                model: card.rows
                RowLayout {
                    Layout.fillWidth: true
                    Text {
                        text: String(modelData.label || "")
                        color: card.tone.fg
                        font.family: Theme.display
                        font.pixelSize: Math.max(8, 52 * card.k)
                        font.weight: Font.Bold
                        Layout.fillWidth: true
                        elide: Text.ElideRight
                    }
                    Text {
                        text: String(modelData.value || "")
                        color: card.tone.accent
                        font.family: Theme.mono
                        font.pixelSize: Math.max(8, 36 * card.k)
                    }
                }
            }
        }

        // Recap grid: label over value, two columns.
        GridLayout {
            visible: (spec.grid || []).length > 0
            Layout.fillWidth: true
            columns: 2
            columnSpacing: 30 * card.k
            rowSpacing: 26 * card.k
            Repeater {
                model: (spec.grid || []).slice(0, card.shape === "story" ? 6 : 4)
                ColumnLayout {
                    Layout.fillWidth: true
                    Layout.preferredWidth: 1
                    spacing: 6 * card.k
                    Rectangle { Layout.fillWidth: true; height: Math.max(1, 2 * card.k); color: card.tone.muted }
                    Text {
                        text: String(modelData.label || "").toUpperCase()
                        color: card.tone.muted
                        font.family: Theme.mono
                        font.pixelSize: Math.max(6, 26 * card.k)
                    }
                    Text {
                        text: String(modelData.value || "")
                        color: card.tone.accent
                        font.family: Theme.display
                        font.weight: Font.Bold
                        font.pixelSize: Math.max(8, 88 * card.k)
                        fontSizeMode: Text.HorizontalFit
                        minimumPixelSize: Math.max(6, 30 * card.k)
                        Layout.fillWidth: true
                    }
                }
            }
        }

        Row {
            visible: card.bars.length > 0
            Layout.fillWidth: true
            Layout.preferredHeight: 260 * card.k
            spacing: 6 * card.k
            Repeater {
                model: card.bars
                Item {
                    width: (card.width - 160 * card.k - 6 * card.k * 23) / 24
                    height: 260 * card.k
                    Rectangle {
                        width: parent.width
                        height: Math.max(4 * card.k, parent.height * Number(modelData))
                        anchors.bottom: parent.bottom
                        radius: 3 * card.k
                        color: Number(modelData) >= 0.999 ? card.tone.accent : card.tone.fg
                        opacity: Number(modelData) >= 0.999 ? 1 : 0.55
                    }
                }
            }
        }

        Item { Layout.fillHeight: true }

        RowLayout {
            Layout.fillWidth: true
            Rectangle { width: 10 * card.k; height: 10 * card.k; radius: 5 * card.k; color: card.tone.accent }
            Text {
                text: "typen.org  ·  Counts only. Never your sentences."
                color: card.tone.muted
                font.family: Theme.mono
                font.pixelSize: Math.max(7, 24 * card.k)
                Layout.fillWidth: true
                elide: Text.ElideRight
            }
        }
    }
}
