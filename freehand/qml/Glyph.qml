import QtQuick

Text {
    property string icon
    text: icon
    font.family: "Segoe Fluent Icons, Segoe MDL2 Assets"
    font.pixelSize: 18
    color: "#F1F2FB"
    verticalAlignment: Text.AlignVCenter; horizontalAlignment: Text.AlignHCenter
    Accessible.ignored: true
}
