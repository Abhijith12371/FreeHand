import QtQuick
import QtQuick.Effects

Rectangle {
    id: g
    property bool lit: false          // violet edge with a glow, for the thing that is happening now
    property bool deep: false         // a large panel, with a shadow under it
    Theme { id: c }
    radius: 16
    color: lit ? "#1E1A40" : c.glass
    border.width: lit ? 1.5 : 1
    border.color: lit ? c.violet : c.edge
    Behavior on border.color { ColorAnimation { duration: 220 } }
    RectangularShadow { visible: g.lit || g.deep; z: -1; anchors.fill: parent; radius: g.radius; blur: g.lit ? 18 : 60; spread: 0; color: g.lit ? "#668B7CFF" : "#B0000004" }
}
