import QtQuick
import QtQuick.Controls.Basic
import QtQuick.Layouts
import Freehand

ApplicationWindow {
    id: win
    required property var app
    property string page: app.needsChoice() ? "welcome" : "home"
    property real t: 0                // the clock that moves the light
    readonly property bool alive: app.motion && visible && visibility !== Window.Minimized && (active || app.busy)
    readonly property var pages: [["home", "Home"], ["brain", "Brain"], ["you", "About you"], ["voice", "Voice"], ["controls", "Controls"]]
    Theme { id: c }
    title: "Freehand"
    width: 1280; height: 800; minimumWidth: 1080; minimumHeight: 690
    color: c.ground
    visible: false

    function go(name) { page = name }
    function focusEntry() { if (page === "welcome") return; page = "home"; home.focusEntry() }

    // 30 pictures a second is plenty for something this slow, and nothing moves when you are in another app.
    Timer { interval: 33; repeat: true; running: win.alive; onTriggered: win.t += 0.033 }

    Glow { shader: "silk"; anchors.fill: parent; time: win.t }

    Item {
        id: top
        width: parent.width; height: 76; z: 5
        Logo { id: mark; x: 32; anchors.verticalCenter: parent.verticalCenter }
        Text { id: word; anchors.left: mark.right; anchors.leftMargin: 12; anchors.verticalCenter: parent.verticalCenter; text: "freehand"; color: c.ink; font.family: "Segoe UI Variable Display Light"; font.pixelSize: 22; font.letterSpacing: 2 }
        Row {
            anchors.left: word.right; anchors.leftMargin: 36; anchors.verticalCenter: parent.verticalCenter; spacing: 2
            visible: win.page !== "welcome"
            Repeater {
                model: win.pages
                AbstractButton {
                    id: nav
                    required property var modelData
                    readonly property bool here: win.page === modelData[0]
                    height: 36; width: label.implicitWidth + 28
                    onClicked: win.go(modelData[0])
                    text: modelData[1]
                    HoverHandler { cursorShape: Qt.PointingHandCursor }
                    contentItem: Text { id: label; text: nav.text; horizontalAlignment: Text.AlignHCenter; verticalAlignment: Text.AlignVCenter; color: nav.here || nav.hovered ? c.ink : c.soft; font.family: c.text; font.pixelSize: 14; font.weight: nav.here ? Font.DemiBold : Font.Normal; Behavior on color { ColorAnimation { duration: 160 } } }
                    background: Rectangle { radius: 12; color: "#262B48"; opacity: nav.here ? 1 : 0; border.width: 1; border.color: nav.visualFocus ? c.white : c.edge; Behavior on opacity { NumberAnimation { duration: 180 } } }
                }
            }
        }
        Glass {   // who is in charge right now
            visible: win.page !== "welcome" || win.app.busy
            anchors.right: parent.right; anchors.rightMargin: 24; anchors.verticalCenter: parent.verticalCenter
            height: 48; width: who.implicitWidth + 30; radius: 17
            Row {
                id: who
                x: 18; height: parent.height; spacing: 12
                Rectangle {
                    width: 9; height: 9; radius: 5; anchors.verticalCenter: parent.verticalCenter
                    color: win.app.paused ? c.rose : win.app.busy ? c.lilac : win.app.current.missing ? c.rose : c.green
                    SequentialAnimation on opacity { running: win.app.busy && !win.app.paused && win.alive; loops: Animation.Infinite; alwaysRunToEnd: true; NumberAnimation { to: 0.3; duration: 700 } NumberAnimation { to: 1; duration: 700 } }
                }
                Text {
                    anchors.verticalCenter: parent.verticalCenter; color: c.ink; font.family: c.text; font.pixelSize: 14
                    text: win.app.paused ? "You have control" : win.app.busy ? "Freehand is controlling your computer" : win.app.current.missing ? win.app.current.name + " needs " + ({ key: "a key", address: "an address", model: "a model" })[win.app.current.missing] : win.app.current.name + (win.app.settings.full_access ? " with full access" : " is ready")
                }
                Btn { visible: win.app.busy; anchors.verticalCenter: parent.verticalCenter; height: 34; glyph: win.app.paused ? "\uE768" : "\uE769"; text: win.app.paused ? "Resume" : "Pause"; onClicked: win.app.pauseClicked() }
                Btn { visible: win.app.busy; anchors.verticalCenter: parent.verticalCenter; height: 34; glyph: "\uE71A"; text: "Stop"; onClicked: win.app.stopClicked() }
                Item { visible: !win.app.busy; width: 2; height: 1 }
            }
        }
    }

    Item {
        id: stage
        anchors.fill: parent; anchors.topMargin: 76
        component Turn: Item {
            id: turn
            property string name
            readonly property bool open: win.page === name
            anchors.fill: parent
            visible: opacity > 0.01; enabled: open; opacity: open ? 1 : 0
            Behavior on opacity { enabled: win.app.motion; NumberAnimation { duration: 240 } }
            transform: Translate { y: turn.open || !win.app.motion ? 0 : 22; Behavior on y { enabled: win.app.motion; NumberAnimation { duration: 380; easing.type: Easing.OutCubic } } }
        }
        component Board: Glass { deep: true; clip: false; width: Math.min(parent.width - 64, 980); height: parent.height - 32; anchors.horizontalCenter: parent.horizontalCenter }
        Turn { name: "home"; Home { id: home; anchors.fill: parent; app: win.app; win: win } }
        Turn { name: "welcome"; Board { width: 720; height: Math.min(parent.height - 32, welcome.needed); Welcome { id: welcome; anchors.fill: parent; app: win.app; onFinished: win.go("home"); onOthers: win.go("brain") } } }
        Turn { name: "brain"; Board { Brain { anchors.fill: parent; app: win.app; open: win.page === "brain" } } }
        Turn { name: "you"; Board { width: 720; height: Math.min(parent.height - 32, you.needed); You { id: you; anchors.fill: parent; app: win.app } } }
        Turn { name: "voice"; Board { width: 720; height: Math.min(parent.height - 32, voice.needed); Voice { id: voice; anchors.fill: parent; app: win.app } } }
        Turn { name: "controls"; Board { width: 720; height: Math.min(parent.height - 32, controls.needed); Controls { id: controls; anchors.fill: parent; app: win.app } } }
    }
}
