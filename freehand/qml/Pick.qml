import QtQuick
import QtQuick.Controls.Basic

// options: a list of {value, label}. picked(value) fires only when the user chooses.
ComboBox {
    id: p
    property var options: []
    property var value
    signal picked(var value)
    Theme { id: c }
    model: options
    textRole: "label"; valueRole: "value"
    implicitHeight: 44
    font.family: c.text; font.pixelSize: 15
    currentIndex: { for (let i = 0; i < options.length; i++) if (options[i].value === value) return i; return -1 }
    onActivated: i => picked(options[i].value)
    leftPadding: 14
    contentItem: Text {
        text: p.displayText; font: p.font; color: c.ink; elide: Text.ElideRight
        verticalAlignment: Text.AlignVCenter; rightPadding: 34
    }
    indicator: Text { x: p.width - 30; anchors.verticalCenter: parent.verticalCenter; text: "\uE70D"; font.family: "Segoe Fluent Icons, Segoe MDL2 Assets"; font.pixelSize: 11; color: c.soft }
    background: Rectangle {
        radius: 12; color: p.hovered ? c.fill2 : c.fill
        border.width: p.visualFocus || p.popup.visible ? 2 : 1; border.color: p.visualFocus || p.popup.visible ? c.violet : c.rule
    }
    delegate: ItemDelegate {
        id: row
        required property var modelData
        required property int index
        width: ListView.view ? ListView.view.width : 0; height: 38
        highlighted: p.highlightedIndex === index
        contentItem: Text { text: row.modelData.label; font: p.font; color: row.highlighted ? c.white : c.ink; elide: Text.ElideRight; verticalAlignment: Text.AlignVCenter }
        background: Rectangle { radius: 8; color: row.highlighted ? c.blue : "transparent" }
    }
    popup: Popup {
        y: p.height + 4; width: p.width; padding: 6
        height: Math.min(contentItem.implicitHeight + 12, 270)
        enter: Transition { NumberAnimation { property: "opacity"; from: 0; to: 1; duration: 120 } }
        contentItem: ListView { clip: true; implicitHeight: contentHeight; model: p.popup.visible ? p.delegateModel : null; currentIndex: p.highlightedIndex; ScrollBar.vertical: ScrollBar {} }
        background: Rectangle { radius: 12; color: c.raised; border.color: c.edge }
    }
}
