import QtQuick
import QtQuick.Controls.Basic

Button {
    id: b
    property bool strong: false
    property bool alert: false
    property string glyph: ""
    Theme { id: c }
    implicitHeight: 40
    leftPadding: 16; rightPadding: 16
    font.family: c.text; font.pixelSize: 14; font.weight: Font.DemiBold
    HoverHandler { cursorShape: Qt.PointingHandCursor }
    contentItem: Row {
        spacing: 9
        Glyph { visible: b.glyph !== ""; icon: b.glyph; font.pixelSize: 15; height: parent.height; color: words.color }
        Text { id: words; text: b.text; font: b.font; height: parent.height; verticalAlignment: Text.AlignVCenter; color: b.strong ? c.night : b.alert ? c.rose : c.ink; opacity: b.enabled ? 1 : 0.6 }
    }
    background: Rectangle {
        radius: 13
        color: b.strong ? (b.hovered ? "#CFC7FF" : c.lilac) : b.hovered ? c.fill2 : "#1A1D2E"
        opacity: b.enabled ? 1 : 0.45
        border.width: b.visualFocus ? 2 : 1
        border.color: b.visualFocus ? c.white : b.strong ? "transparent" : b.hovered ? c.violet : c.edge
        Behavior on color { ColorAnimation { duration: 140 } }
        Behavior on border.color { ColorAnimation { duration: 140 } }
    }
    scale: down ? 0.96 : 1
    Behavior on scale { NumberAnimation { duration: 130; easing.type: Easing.OutBack } }
}
