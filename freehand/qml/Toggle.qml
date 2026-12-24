import QtQuick
import QtQuick.Controls.Basic
import QtQuick.Layouts

// A switch with its explanation. It shows `on` and never changes by itself: flipped(want) asks the page to do it.
AbstractButton {
    id: s
    property bool on: false
    property string detail: ""
    signal flipped(bool want)
    Theme { id: c }
    Accessible.role: Accessible.CheckBox
    Accessible.checked: on
    onClicked: flipped(!on)
    HoverHandler { cursorShape: Qt.PointingHandCursor }
    contentItem: RowLayout {
        spacing: 16
        ColumnLayout {
            Layout.fillWidth: true; spacing: 2
            Text { text: s.text; color: c.ink; font.family: c.text; font.pixelSize: 15; font.weight: Font.DemiBold; Layout.fillWidth: true; wrapMode: Text.WordWrap }
            Text { text: s.detail; visible: text !== ""; color: c.soft; font.family: c.text; font.pixelSize: 14; Layout.fillWidth: true; wrapMode: Text.WordWrap }
        }
        Rectangle {
            implicitWidth: 48; implicitHeight: 28; radius: 14; color: s.on ? c.violet : "#3B405E"
            border.width: s.visualFocus ? 3 : 0; border.color: c.ink
            Behavior on color { ColorAnimation { duration: 160 } }
            Rectangle { width: 22; height: 22; radius: 11; y: 3; x: s.on ? 23 : 3; color: "white"; Behavior on x { NumberAnimation { duration: 200; easing.type: Easing.OutBack } } }
        }
    }
}
