import QtQuick
import QtQuick.Layouts

// .card: a bordered paper panel. Children go into the inner column.
Rectangle {
    id: card
    default property alias content: inner.data
    property int padding: 18
    property alias spacing: inner.spacing

    Layout.fillWidth: true
    implicitHeight: inner.implicitHeight + padding * 2
    radius: Theme.radius
    color: Theme.surface
    border.color: Theme.line
    border.width: 1

    Repeater {
        model: Theme.dark ? 0 : 3
        Rectangle {
            required property int index
            z: -1
            x: -index
            y: 1 + index * 2
            width: card.width + index * 2
            height: card.height
            radius: card.radius + index
            color: Theme.shadow
        }
    }

    ColumnLayout {
        id: inner
        anchors.fill: parent
        anchors.margins: card.padding
        spacing: Theme.gap
    }
}
