pragma Singleton
import QtQuick

// Typen design tokens: the same ink / paper / line / proof palette as the
// website (site/src/app/globals.css), in light and dark. Syne for display
// text, the system UI font for body copy, a monospace for eyebrows and code.
QtObject {
    id: theme

    property bool dark: false
    property string displayFamily: ""   // Syne, set by Main.qml from the bridge

    // --- palette --------------------------------------------------------
    readonly property color ink:        dark ? "#ffffff" : "#2b2723"
    readonly property color ink1:       dark ? "#f5f5f5" : "#332e29"
    readonly property color ink2:       dark ? "#e8e8e8" : "#3d3731"
    readonly property color ink3:       dark ? "#d9d9d9" : "#4a433c"
    readonly property color inkMuted:   dark ? "#a6a6a6" : "#6b635a"
    readonly property color inkFaint:   dark ? "#757575" : "#8f867b"
    readonly property color paper:      dark ? "#000000" : "#f7f3ec"
    readonly property color paper1:     dark ? "#0a0a0a" : "#faf7f1"
    readonly property color paper2:     dark ? "#111111" : "#efe9df"
    readonly property color paper3:     dark ? "#1a1a1a" : "#e6dfd3"
    readonly property color line:       dark ? "#262626" : "#e7e0d5"
    readonly property color lineStrong: dark ? "#3a3a3a" : "#cfc5b7"
    readonly property color proof:      dark ? "#ff5a3c" : "#d9462a"
    readonly property color proofStrong:dark ? "#ff7b61" : "#b83a21"
    readonly property color proofSoft:  dark ? "#2a120c" : "#fbeae3"
    readonly property color ok:         dark ? "#5fd38d" : "#2f8a55"
    // Raised surfaces and controls: white cards on the warm page in the light theme.
    readonly property color surface:    dark ? "#000000" : "#ffffff"
    readonly property color sidebar:    dark ? "#0a0a0a" : "#f1ebe1"
    readonly property color field:      dark ? "#000000" : "#fcfaf6"
    readonly property color focus:      dark ? "#ffffff" : "#a89c8d"
    readonly property color shadow:     dark ? "transparent" : "#0d4a3a28"

    // --- type -----------------------------------------------------------
    readonly property string sans: Qt.application.font.family
    readonly property string display: displayFamily !== "" ? displayFamily : sans
    readonly property string mono: Qt.platform.os === "windows" ? "Cascadia Mono" : (Qt.platform.os === "osx" ? "Menlo" : "DejaVu Sans Mono")

    readonly property int fsEyebrow: 11
    readonly property int fsSmall: 12
    readonly property int fsBody: 13
    readonly property int fsLead: 15
    readonly property int fsTitle: 26
    readonly property int fsHero: 34

    // --- geometry -------------------------------------------------------
    readonly property int radius: dark ? 8 : 12
    readonly property int radiusSm: dark ? 4 : 7
    readonly property int gutter: 28
    readonly property int gap: 12
    readonly property int sidebarWidth: 236
    readonly property int controlHeight: 32
}
