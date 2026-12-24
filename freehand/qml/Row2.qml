import QtQuick
import QtQuick.Layouts

// A label above whatever is put inside.
ColumnLayout {
    property string label
    property string hint: ""
    Theme { id: c }
    spacing: 6
    Layout.fillWidth: true
    Text { text: parent.label; color: c.ink; font.family: c.text; font.pixelSize: 14; font.weight: Font.DemiBold }
    Text { text: parent.hint; visible: text !== ""; color: c.soft; font.family: c.text; font.pixelSize: 13; wrapMode: Text.WordWrap; Layout.fillWidth: true }
}
