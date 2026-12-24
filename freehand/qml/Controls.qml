import QtQuick
import QtQuick.Controls.Basic
import QtQuick.Layouts

Sheet {
    id: page
    property var app
    property bool asking: false
    property string made: ""
    title: "Controls"
    Theme { id: c }
    Toggle {
        Layout.fillWidth: true; text: "Full access"
        detail: page.app.settings.full_access ? "On. Freehand sends, submits, deletes and buys without asking you first." : "Off. Freehand asks before it sends, submits, deletes or buys anything."
        on: page.app.settings.full_access
        onFlipped: want => { if (want) page.asking = true; else page.app.setFullAccess(false) }
    }
    Rectangle {
        visible: page.asking; Layout.fillWidth: true; radius: 16; color: c.coral; implicitHeight: warn.implicitHeight + 36
        ColumnLayout {
            id: warn
            x: 18; y: 18; width: parent.width - 36; spacing: 12
            Text { Layout.fillWidth: true; wrapMode: Text.WordWrap; color: c.ink; font.family: c.text; font.pixelSize: 15; lineHeight: 1.2
                text: "Freehand will send messages, submit forms, delete files, run commands, upload files and buy things without asking you first. A mistake, a misheard word or a trick on a web page could do something you can't undo.\n\nIt still won't type passwords or card numbers. Press Esc twice to stop it at any time." }
            RowLayout {
                spacing: 10
                Btn { text: "Keep it off"; strong: true; onClicked: page.asking = false }
                Btn { text: "Turn on full access"; onClicked: { page.asking = false; page.app.setFullAccess(true) } }
            }
        }
    }
    Row2 {
        label: "Cursor speed"
        RowLayout {
            spacing: 14
            Text { text: "Fast"; color: c.soft; font.family: c.text; font.pixelSize: 14 }
            Slider {
                id: speed
                Layout.fillWidth: true; from: 0; to: 800; stepSize: 20; value: page.app.settings.cursor_ms
                onPressedChanged: if (!pressed) page.app.put("cursor_ms", value)
                onMoved: if (!pressed) page.app.put("cursor_ms", value)
                Accessible.name: "Cursor speed"
                background: Rectangle { x: speed.leftPadding; y: speed.topPadding + speed.availableHeight / 2 - 3; width: speed.availableWidth; height: 6; radius: 3; color: c.rule
                    Rectangle { width: speed.visualPosition * parent.width; height: 6; radius: 3; color: c.violet } }
                handle: Rectangle { x: speed.leftPadding + speed.visualPosition * (speed.availableWidth - width); y: speed.topPadding + speed.availableHeight / 2 - 12; width: 24; height: 24; radius: 12; color: c.white; border.color: c.violet; border.width: speed.visualFocus ? 7 : 5 }
            }
            Text { text: "Easy to follow"; color: c.soft; font.family: c.text; font.pixelSize: 14 }
        }
    }
    Row2 {
        label: "While it works"
        GridLayout {
            columns: 2; columnSpacing: 24; rowSpacing: 8; Layout.topMargin: 4
            component Key: Text { color: c.ink; font.family: c.text; font.pixelSize: 15; font.weight: Font.DemiBold }
            component Does: Text { color: c.soft; font.family: c.text; font.pixelSize: 15; Layout.fillWidth: true; wrapMode: Text.WordWrap }
            Key { text: "Esc twice" } Does { text: "Stop right away" }
            Key { text: "Ctrl+Alt+Space" } Does { text: "Start or stop listening" }
            Key { text: "Move the mouse" } Does { text: "Take over. Freehand waits, then looks again" }
            Key { text: "Say something new" } Does { text: "Change direction" }
        }
    }
    RowLayout {
        spacing: 10; Layout.topMargin: 6
        Btn { text: "Add to desktop and Start menu"; onClicked: page.made = page.app.addShortcuts() ? "Added. Look for the Freehand icon." : "Windows did not allow it. You can still start Freehand.bat." }
        Btn { text: "Quit Freehand"; onClicked: page.app.quitClicked() }
    }
    Text { visible: text !== ""; text: page.made; color: c.ink; font.family: c.text; font.pixelSize: 15 }
}
