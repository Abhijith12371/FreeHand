import QtQuick
import QtQuick.Controls.Basic

TextField {
    id: f
    Theme { id: c }
    implicitHeight: 44
    leftPadding: 14; rightPadding: 14
    font.family: c.text; font.pixelSize: 15
    color: c.ink; placeholderTextColor: c.soft
    selectionColor: c.blue; selectedTextColor: c.white
    selectByMouse: true
    background: Rectangle {
        radius: 12; color: c.fill
        border.width: f.activeFocus ? 2 : 1; border.color: f.activeFocus ? c.violet : c.rule
        Behavior on border.color { ColorAnimation { duration: 140 } }
    }
}
