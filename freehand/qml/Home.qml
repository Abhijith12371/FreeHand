import QtQuick
import QtQuick.Controls.Basic
import QtQuick.Effects
import QtQuick.Layouts
import Freehand

Item {
    id: home
    property var app
    property var win
    property string request: ""
    property string answer: ""
    property bool ok: true
    property string front: ""
    property var at: ({ x: 0.5, y: 0.5 })
    readonly property string model: app.current.model || app.current.name
    readonly property bool started: request !== ""
    Theme { id: c }
    function focusEntry() { entry.forceActiveFocus() }
    function send() { const t = entry.text.trim(); if (t) { entry.clear(); app.submitted(t) } }
    function begin(words) { entry.text = words; entry.forceActiveFocus(); entry.cursorPosition = words.length }

    ListModel { id: steps }
    Connections {
        target: home.app
        function onTaskStarted(text) { steps.clear(); home.answer = ""; home.ok = true; home.request = text }
        function onStepAdded(text) { steps.append({ words: text }) }
        function onTaskEnded(text, ok) { home.ok = ok; home.answer = text }
    }
    Timer { interval: 3000; repeat: true; triggeredOnStart: true; running: home.visible && home.win.visible && home.win.active && !home.started; onTriggered: home.app.lookAround() }
    Timer { interval: 50; repeat: true; running: home.app.busy && home.win.alive; onTriggered: home.at = home.app.pointer() }
    Timer { interval: 700; repeat: true; triggeredOnStart: true; running: home.app.busy; onTriggered: { const n = home.app.frontApp(); if (n) home.front = n } }

    // --- the right-hand panel: what is going on ---
    Glass {
        id: board
        deep: true
        x: home.width * 0.412; y: 10; width: home.width - x - 24; height: home.height - 10 - 88
        readonly property real inset: card.x + card.width - x + 26   // clear of the card in front of it

        Row {
            x: 24; height: 46; spacing: 11
            Logo { width: 24; height: 15; anchors.verticalCenter: parent.verticalCenter }
            Text { text: "Live workspace"; color: c.ink; font.family: c.text; font.pixelSize: 15; anchors.verticalCenter: parent.verticalCenter }
            Rectangle { width: 1; height: 18; color: c.edge; anchors.verticalCenter: parent.verticalCenter }
            Rectangle { width: 8; height: 8; radius: 4; color: home.app.current.missing ? c.rose : c.green; anchors.verticalCenter: parent.verticalCenter }
            Text { text: home.app.current.missing ? "Not set up" : home.app.current.name + (home.model !== home.app.current.name ? "  " + home.model : ""); color: c.ink; font.family: c.text; font.pixelSize: 13; anchors.verticalCenter: parent.verticalCenter }
        }
        Glyph { icon: "\uE7F4"; anchors.right: parent.right; anchors.rightMargin: 22; height: 46; color: c.soft }
        Rectangle { y: 46; width: parent.width; height: 1; color: c.rule }

        RowLayout {
            id: head
            x: board.inset; y: 62; width: board.width - x - 26; height: 62; spacing: 16
            Rectangle {
                implicitWidth: 56; implicitHeight: 56; radius: 14; color: "#1A1F3C"; border.color: c.edge
                Logo { anchors.centerIn: parent; width: 32; height: 21 }
            }
            ColumnLayout {
                spacing: 1; Layout.fillWidth: true
                Text { Layout.fillWidth: true; text: home.started ? home.request : "Your desktop"; textFormat: Text.PlainText; elide: Text.ElideRight; color: c.ink; font.family: c.display; font.pixelSize: 25 }
                Text {
                    Layout.fillWidth: true; elide: Text.ElideRight; color: c.soft; font.family: c.text; font.pixelSize: 15
                    text: !home.started ? (home.app.windows.length ? "What you have open right now" : "Nothing is open yet")
                        : home.app.paused ? "Paused. Take your time" : home.app.busy ? "Freehand is working" + (home.front ? " in " + home.front : "") : home.ok ? "Finished" : "Not finished"
                }
            }
            Btn { visible: home.started && !home.app.busy; text: "Clear"; onClicked: { home.request = ""; home.answer = ""; steps.clear() } }
        }

        // The screen itself, following the mouse
        Rectangle {
            id: view
            visible: home.app.busy && home.app.frame > 0
            x: board.inset; y: 136; width: board.width - x - 26; height: Math.max(120, board.height - 136 - 58 - list.wanted - 14)
            radius: 14; color: "#0B0D17"; border.color: c.edge
            Item {
                id: hole
                anchors.fill: parent; anchors.margins: 1
                layer.enabled: true
                layer.effect: MultiEffect { maskEnabled: true; maskSource: roundness; maskThresholdMin: 0.5; maskSpreadAtMin: 1 }
                Image {
                    id: shot
                    width: Math.max(hole.width, hole.height * 1.6); height: width * (implicitHeight / Math.max(1, implicitWidth))
                    x: Math.min(0, Math.max(hole.width - width, hole.width / 2 - home.at.x * width))
                    y: Math.min(0, Math.max(hole.height - height, hole.height / 2 - home.at.y * height))
                    cache: false; mipmap: true
                    source: home.app.frame > 0 ? "image://live/screen/" + home.app.frame : ""
                    Behavior on y { enabled: home.app.motion; SmoothedAnimation { velocity: 420 } }
                }
            }
            Item { id: roundness; anchors.fill: hole; layer.enabled: true; visible: false; Rectangle { anchors.fill: parent; radius: 13 } }
            Item {   // Freehand's cursor
                x: 1 + shot.x + home.at.x * shot.width; y: 1 + shot.y + home.at.y * shot.height
                Behavior on x { enabled: home.app.motion; SmoothedAnimation { duration: 90 } }
                Behavior on y { enabled: home.app.motion; SmoothedAnimation { duration: 90 } }
                Pointer {}
                Rectangle {
                    x: parent.x + 24 + width > view.width - 10 ? -width - 8 : 20; y: parent.y + 54 > view.height ? -40 : 20
                    width: Math.min(tag.implicitWidth + 24, 260); height: 30; radius: 11; color: "#2B2560"; border.color: c.violet
                    visible: tag.text !== ""
                    Text { id: tag; x: 12; width: parent.width - 24; height: parent.height; verticalAlignment: Text.AlignVCenter; elide: Text.ElideRight; textFormat: Text.PlainText; color: c.ink; font.family: c.text; font.pixelSize: 13; text: home.app.paused ? "Waiting for you" : home.app.status }
                }
            }
        }

        // Open windows before a task, the answer after it
        Rectangle {
            visible: !home.started
            x: board.inset; y: 136; width: board.width - x - 26; height: Math.min(open.count * 48 + 12, board.height - 136 - 58 - 156)
            radius: 14; color: "#80141726"; border.color: c.edge; clip: true
            ListView {
                id: open
                anchors.fill: parent; anchors.margins: 6; interactive: false; model: home.app.windows
                delegate: AbstractButton {
                    id: one
                    required property var modelData
                    required property int index
                    width: ListView.view.width; height: 48; hoverEnabled: true
                    onClicked: home.begin("In " + modelData.app + ", ")
                    HoverHandler { cursorShape: Qt.PointingHandCursor }
                    Accessible.name: modelData.title
                    background: Glass { visible: one.hovered || one.visualFocus; lit: true; radius: 10; anchors.margins: 1 }
                    contentItem: RowLayout {
                        spacing: 14
                        Image { source: "image://live/icon/" + one.modelData.path; sourceSize.width: 48; Layout.preferredWidth: 26; Layout.preferredHeight: 26; Layout.leftMargin: 10; smooth: true; mipmap: true }
                        Text { text: one.modelData.title; textFormat: Text.PlainText; Layout.fillWidth: true; elide: Text.ElideRight; color: c.ink; font.family: c.text; font.pixelSize: 15 }
                        Text { text: one.modelData.app; Layout.preferredWidth: 96; Layout.rightMargin: 6; elide: Text.ElideRight; horizontalAlignment: Text.AlignRight; color: c.soft; font.family: c.text; font.pixelSize: 14 }
                    }
                    Rectangle { visible: one.index > 0 && !one.hovered; width: parent.width - 16; x: 8; height: 1; color: c.rule }
                }
            }
        }
        Glass {
            id: reply
            visible: home.answer !== "" && !home.app.busy
            lit: home.ok
            x: board.inset; y: 136; width: board.width - x - 26; height: Math.min(said.implicitHeight + 36, board.height - 136 - 58 - list.wanted - 14)
            color: home.ok ? "#1E1A40" : c.coral
            Flickable {
                anchors.fill: parent; anchors.margins: 18; contentHeight: said.implicitHeight; clip: true; boundsBehavior: Flickable.StopAtBounds
                ScrollBar.vertical: ScrollBar {}
                TextEdit { id: said; width: parent.width - 8; text: home.answer; textFormat: TextEdit.PlainText; readOnly: true; selectByMouse: true; wrapMode: TextEdit.Wrap; color: c.ink; selectionColor: c.blue; selectedTextColor: c.white; font.family: c.text; font.pixelSize: 16 }
            }
            opacity: visible ? 1 : 0
            Behavior on opacity { NumberAnimation { duration: 320 } }
        }

        // The steps, newest at the bottom; before a task, things to try
        Rectangle {
            id: list
            readonly property int rows: home.started ? Math.min(steps.count, home.app.busy ? 3 : 5) : 3
            readonly property real wanted: rows ? rows * 46 + 12 : 0
            visible: rows > 0
            x: board.inset; width: board.width - x - 26; height: wanted
            y: home.started && !home.app.busy ? reply.y + reply.height + 14 : board.height - 58 - height
            radius: 14; color: "#80141726"; border.color: c.edge
            Behavior on height { enabled: home.app.motion; NumberAnimation { duration: 260; easing.type: Easing.OutCubic } }
            ListView {
                id: trail
                visible: home.started
                anchors.fill: parent; anchors.margins: 6; clip: true; model: steps; boundsBehavior: Flickable.StopAtBounds
                onCountChanged: positionViewAtEnd()
                onHeightChanged: positionViewAtEnd()
                add: Transition { enabled: home.app.motion; NumberAnimation { property: "opacity"; from: 0; to: 1; duration: 260 } NumberAnimation { property: "x"; from: 26; to: 0; duration: 340; easing.type: Easing.OutCubic } }
                delegate: Item {
                    id: step
                    required property string words
                    required property int index
                    readonly property bool now: index === steps.count - 1 && home.app.busy
                    readonly property bool bad: index === steps.count - 1 && !home.app.busy && !home.ok
                    width: ListView.view.width; height: 46
                    Glass { anchors.fill: parent; anchors.margins: 1; lit: step.now; visible: step.now; radius: 11 }
                    RowLayout {
                        anchors.fill: parent; anchors.leftMargin: 14; anchors.rightMargin: 10; spacing: 14
                        Item {
                            implicitWidth: 20; implicitHeight: 20
                            Rectangle { anchors.fill: parent; radius: 10; color: "transparent"; border.width: 1.6; border.color: step.bad ? c.rose : step.now ? "#4C4590" : c.green }
                            Glyph { visible: !step.now; anchors.centerIn: parent; icon: step.bad ? "\uE711" : "\uE73E"; font.pixelSize: 10; color: step.bad ? c.rose : c.green }
                            Item {
                                visible: step.now; anchors.fill: parent
                                RotationAnimator on rotation { from: 0; to: 360; duration: 1000; loops: Animation.Infinite; running: step.now && home.win.alive && !home.app.paused }
                                Rectangle { width: 6; height: 6; radius: 3; x: 7; y: -2; color: c.lilac }
                            }
                        }
                        Text { text: step.words; textFormat: Text.PlainText; Layout.fillWidth: true; elide: Text.ElideRight; color: c.ink; font.family: c.text; font.pixelSize: 15 }
                        Rectangle {
                            implicitWidth: badge.implicitWidth + 22; implicitHeight: 27; radius: 13
                            color: step.bad ? c.coral : step.now ? "#2B2560" : "#142A20"; border.color: step.bad ? "#7A3A5A" : step.now ? "#5C50B0" : "#24513A"
                            Text { id: badge; anchors.centerIn: parent; text: step.bad ? "Stopped here" : step.now ? (home.app.paused ? "Paused" : "In progress") : "Completed"; color: step.bad ? c.rose : step.now ? c.mist : c.green; font.family: c.text; font.pixelSize: 13 }
                        }
                    }
                }
            }
            Column {
                visible: !home.started
                anchors.fill: parent; anchors.margins: 6
                Repeater {
                    model: [["\uE8A5", "Fill in this form with my details"], ["\uE8B7", "Find my resume and open it"], ["\uE774", "Read this page and tell me the main points"]]
                    AbstractButton {
                        id: idea
                        required property var modelData
                        width: parent.width; height: 46
                        onClicked: home.begin(modelData[1])
                        HoverHandler { cursorShape: Qt.PointingHandCursor }
                        Accessible.name: modelData[1]
                        background: Glass { visible: idea.hovered || idea.visualFocus; lit: true; radius: 11 }
                        contentItem: RowLayout {
                            spacing: 14
                            Glyph { icon: idea.modelData[0]; Layout.leftMargin: 12; color: c.soft }
                            Text { text: idea.modelData[1]; Layout.fillWidth: true; color: c.ink; font.family: c.text; font.pixelSize: 15; elide: Text.ElideRight }
                            Rectangle { implicitWidth: 48; implicitHeight: 27; radius: 13; color: "#1A1D2E"; border.color: c.edge; Layout.rightMargin: 4; Text { anchors.centerIn: parent; text: "Try"; color: c.soft; font.family: c.text; font.pixelSize: 13 } }
                        }
                    }
                }
            }
        }
        Row {
            x: board.inset; y: board.height - 48; height: 36; spacing: 10
            Text { text: "Start with"; color: c.soft; font.family: c.text; font.pixelSize: 14; height: parent.height; verticalAlignment: Text.AlignVCenter; rightPadding: 8 }
            Repeater {
                model: [["\uE8B7", "Files", "Open Files and "], ["\uE774", "Browser", "Open my browser and "], ["\uE787", "Calendar", "Open Calendar and "]]
                Btn { required property var modelData; height: 34; glyph: modelData[0]; text: modelData[1]; font.weight: Font.Normal; onClicked: home.begin(modelData[2]) }
            }
        }
    }

    // --- the card in front: the voice of it ---
    Glass {
        id: card
        deep: true
        color: "#F2111426"
        radius: 24
        x: home.width * 0.025; width: home.width * 0.425
        y: home.height * 0.31; height: home.height - y - 116

        Column {
            x: 34; anchors.bottom: composer.top; anchors.bottomMargin: 20; width: aside.x - 48; spacing: 2
            Text {
                width: parent.width; color: c.ink; font.family: c.serif; font.pixelSize: Math.min(52, home.width * 0.038); elide: Text.ElideRight
                text: home.app.paused ? "Over to you." : home.app.busy ? "On it." : home.app.listening ? "I'm listening." : home.answer ? (home.ok ? "Done." : "I got stuck.") : "I'm here."
            }
            Text {
                width: parent.width; wrapMode: Text.WordWrap; maximumLineCount: 2; elide: Text.ElideRight; color: c.soft; font.family: c.text; font.pixelSize: 17
                text: home.app.paused ? "Freehand waits until you resume" : home.app.busy ? (home.front ? "Working in " + home.front : "Getting started") : home.app.listening ? "Say what you need" : home.answer ? "What's next?" : "What can I take off your hands?"
            }
        }
        Column {
            id: aside
            x: parent.width * 0.62; width: parent.width - x - 22
            anchors.bottom: composer.top; anchors.bottomMargin: 20
            component Line: Item {
                property string icon
                property string words
                property bool on: false
                width: parent.width; height: 46
                Glyph { icon: parent.icon; height: parent.height; width: 22; color: c.ink }
                Text { x: 36; width: parent.width - 56; height: parent.height; verticalAlignment: Text.AlignVCenter; text: parent.words; elide: Text.ElideRight; color: c.ink; font.family: c.text; font.pixelSize: 14 }
                Rectangle { anchors.right: parent.right; anchors.verticalCenter: parent.verticalCenter; width: 8; height: 8; radius: 4; color: parent.on ? c.lilac : "#4A4E68"; Behavior on color { ColorAnimation { duration: 240 } } }
                Rectangle { y: parent.height - 1; width: parent.width; height: 1; color: c.rule }
            }
            Line { icon: "\uE7F4"; words: home.app.paused ? "Screen: yours" : home.app.busy ? "Screen: watching" : "Screen: not watching"; on: home.app.busy && !home.app.paused }
            Line { icon: "\uE720"; words: home.app.settings.voice + (home.app.listening ? ": listening" : ": off"); on: home.app.listening }
            Line { icon: "\uE99A"; words: home.app.current.missing ? "Brain not set up" : home.model; on: home.app.busy && !home.app.paused }
            Item {
                width: parent.width; height: 40
                visible: home.app.busy && !home.app.paused
                Row {
                    spacing: 5; anchors.verticalCenter: parent.verticalCenter
                    Repeater { model: 3
                        Rectangle { id: dot; required property int index; width: 6; height: 6; radius: 3; color: c.lilac
                            SequentialAnimation on opacity { running: home.app.busy && home.win.alive; loops: Animation.Infinite; PauseAnimation { duration: dot.index * 160 } NumberAnimation { from: 0.25; to: 1; duration: 300 } NumberAnimation { to: 0.25; duration: 300 } PauseAnimation { duration: 480 - dot.index * 160 } } }
                    }
                }
                Text { x: 36; width: parent.width - 36; height: parent.height; verticalAlignment: Text.AlignVCenter; elide: Text.ElideRight; textFormat: Text.PlainText; text: home.app.status; color: c.ink; font.family: c.text; font.pixelSize: 14 }
            }
        }
        Rectangle { x: aside.x - 20; y: aside.y; width: 1; height: aside.height; color: c.rule }

        Text {
            visible: text !== "" && !home.app.busy
            anchors.bottom: composer.top; anchors.bottomMargin: 2; x: 34; width: parent.width - 60; elide: Text.ElideRight; textFormat: Text.PlainText
            text: home.app.busy ? "" : home.app.status; color: c.rose; font.family: c.text; font.pixelSize: 13
        }
        Rectangle {
            id: composer
            x: 20; width: parent.width - 40; height: 66; anchors.bottom: parent.bottom; anchors.bottomMargin: 22
            radius: 22; color: "#252A41"; border.width: entry.activeFocus ? 1.5 : 1; border.color: home.app.listening ? c.lilac : entry.activeFocus ? "#7C78B8" : c.edge
            Behavior on border.color { ColorAnimation { duration: 180 } }
            RowLayout {
                anchors.fill: parent; anchors.leftMargin: 8; anchors.rightMargin: 14; spacing: 4
                TextField {
                    id: entry
                    Layout.fillWidth: true; Layout.fillHeight: true; leftPadding: 14; background: null
                    placeholderText: home.app.busy ? "Change direction, or add something" : "Tell Freehand what to do"
                    placeholderTextColor: c.soft; color: c.ink; font.family: c.text; font.pixelSize: 16; selectByMouse: true
                    selectionColor: c.blue; selectedTextColor: c.white
                    Accessible.name: "Tell Freehand what to do"
                    onAccepted: home.send()
                }
                AbstractButton {
                    id: mic
                    implicitWidth: home.app.listening ? 92 : 44; implicitHeight: 44
                    Behavior on implicitWidth { enabled: home.app.motion; NumberAnimation { duration: 260; easing.type: Easing.OutCubic } }
                    onClicked: home.app.micClicked()
                    Accessible.name: home.app.listening ? "Stop listening" : "Talk"
                    HoverHandler { cursorShape: Qt.PointingHandCursor }
                    ToolTip.visible: hovered; ToolTip.delay: 500; ToolTip.text: "Talk (Ctrl+Alt+Space)"
                    background: Rectangle { radius: 15; color: mic.hovered ? "#343A58" : "transparent"; border.width: mic.visualFocus ? 2 : 0; border.color: c.white }
                    contentItem: Item {
                        clip: true
                        Glyph { width: 44; height: parent.height; icon: "\uE720"; font.pixelSize: 19; color: home.app.listening ? c.lilac : c.ink }
                        Row {
                            x: 42; anchors.verticalCenter: parent.verticalCenter; spacing: 3; opacity: home.app.listening ? 1 : 0
                            Behavior on opacity { NumberAnimation { duration: 200 } }
                            Repeater { model: 8
                                Rectangle { required property int index; width: 2.5; radius: 1.5; color: c.lilac; anchors.verticalCenter: parent.verticalCenter
                                    height: 4 + 20 * Math.min(1, home.app.level * 1.3) * (0.45 + 0.55 * Math.abs(Math.sin(home.win.t * 7 + index * 1.7)))
                                    Behavior on height { enabled: home.app.motion; NumberAnimation { duration: 90 } } }
                            }
                        }
                    }
                }
                AbstractButton {
                    id: go
                    implicitWidth: 42; implicitHeight: 42
                    enabled: entry.text.trim() !== ""
                    onClicked: home.send()
                    Accessible.name: "Start"
                    HoverHandler { cursorShape: Qt.PointingHandCursor }
                    scale: down ? 0.92 : 1
                    Behavior on scale { NumberAnimation { duration: 130; easing.type: Easing.OutBack } }
                    background: Rectangle { radius: 21; color: go.enabled ? (go.hovered ? "#D2CAFF" : c.lilac) : "#4A4774"; border.width: go.visualFocus ? 2 : 0; border.color: c.white; Behavior on color { ColorAnimation { duration: 200 } } }
                    contentItem: Glyph { icon: "\uE724"; font.pixelSize: 17; color: go.enabled ? c.night : "#A9A5D0" }
                }
            }
        }
    }

    Glow {
        id: orb
        readonly property real size: Math.min(home.width * 0.31, home.height * 0.58)
        property real clock: 0
        width: size; height: size
        x: card.x + card.width * 0.32 - size / 2; y: card.y + card.height * 0.13 - size / 2 + 4
        time: clock
        Connections { target: home.win; function onTChanged() { orb.clock += 0.033 * orb.speed } }
        property real speed: home.app.paused ? 0.25 : home.app.busy ? 3.2 : home.app.listening ? 1.8 : 1
        energy: home.app.busy && !home.app.paused ? 1 : 0
        voice: home.app.listening ? Math.min(1, 0.12 + home.app.level) : 0
        warm: home.answer !== "" && !home.ok && !home.app.busy ? 0.8 : 0
        Behavior on speed { enabled: home.app.motion; NumberAnimation { duration: 900; easing.type: Easing.InOutQuad } }
        Behavior on energy { enabled: home.app.motion; NumberAnimation { duration: 800 } }
        Behavior on voice { enabled: home.app.motion; NumberAnimation { duration: 110 } }
        Behavior on warm { enabled: home.app.motion; NumberAnimation { duration: 700 } }
        scale: arrive
        property real arrive: home.app.motion ? 0.6 : 1
        opacity: (arrive - 0.6) / 0.4 + (home.app.motion ? 0 : 1)
        NumberAnimation on arrive { running: home.app.motion && home.win.visible; to: 1; duration: 1300; easing.type: Easing.OutBack; easing.overshoot: 0.8 }
        HoverHandler { cursorShape: Qt.PointingHandCursor }
        TapHandler { onTapped: home.app.micClicked() }
        Accessible.role: Accessible.Button; Accessible.name: "Talk"
    }

    Btn {
        anchors.right: parent.right; anchors.rightMargin: 24; anchors.bottom: parent.bottom; anchors.bottomMargin: 22
        height: 48; visible: home.app.busy
        glyph: home.app.paused ? "\uE768" : "\uE962"; text: home.app.paused ? "Give it back" : "Take control"
        onClicked: home.app.pauseClicked()
    }
    Text {
        x: card.x + 14; anchors.bottom: parent.bottom; anchors.bottomMargin: 36
        text: "Press Esc twice to stop at any time"; color: c.soft; font.family: c.text; font.pixelSize: 14
    }
}
