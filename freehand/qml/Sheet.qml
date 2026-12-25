import QtQuick
import QtQuick.Controls.Basic
import QtQuick.Layouts

// A white page with a title. What is put inside is stacked and scrolls.
Rectangle {
    id: sheet
    property string title
    readonly property real needed: col.implicitHeight + 78
    default property alias body: col.data
    property alias gap: col.spacing
    Theme { id: c }
    color: "transparent"
    ScrollView {
        id: view
        anchors.fill: parent
        contentWidth: availableWidth
        ColumnLayout {
            id: col
            x: 40; y: 34
            width: Math.min(view.availableWidth - 80, 620)
            spacing: 22
            Text { text: sheet.title; color: c.ink; font.family: c.serif; font.pixelSize: 36; Layout.fillWidth: true }
        }
        contentHeight: col.implicitHeight + 74
    }
}
