import QtQuick
import QtQuick.Controls.Basic
import QtQuick.Layouts

// The first thing a new user sees: nothing works until an AI is chosen. No choice is made for them.
Sheet {
    id: page
    property var app
    property string chosen: ""
    property string result: ""
    property bool testing: false
    signal finished()
    signal others()
    readonly property var p: app.providers.find(o => o.id === chosen) || null
    readonly property var choices: [
        ["free", "Free online", "No key and no account. Slower, and makes more mistakes."],
        ["deepseek", "DeepSeek", "Quick and low cost. You pay DeepSeek with your own key."],
        ["local", "On this PC", "Free and private. Needs Ollama and a graphics card with 6 GB."]]
    title: "Choose the AI behind Freehand"
    gap: 14
    Theme { id: c }
    function pick(id) { chosen = id; result = ""; testing = false; key.clear() }
    function start() {
        if (!p || testing) return
        if (chosen === "free") { app.put("brain", "free"); finished(); return }
        if (chosen === "deepseek") {
            if (!key.text.trim() && !p.hasKey) { result = "Paste your DeepSeek key first."; return }
            app.saveKey("deepseek", key.text)
        }
        result = ""; testing = true; app.test(chosen)
    }
    Connections {
        target: page.app
        enabled: page.testing
        function onTested(id, ok, message) {
            if (id !== page.chosen) return
            page.testing = false
            if (ok) { page.app.put("brain", id); page.finished() }
            else page.result = message + (id === "local" ? " Install it from ollama.com, then run this in a terminal: ollama pull " + page.p.model : "")
        }
    }

    Text { Layout.fillWidth: true; Layout.topMargin: -8; text: "It reads your screen and decides each step. You can change it at any time under Brain."; color: c.soft; font.family: c.text; font.pixelSize: 16; wrapMode: Text.WordWrap }
    ColumnLayout {
        spacing: 8; Layout.fillWidth: true
        Repeater {
            model: page.choices
            AbstractButton {
                id: row
                required property var modelData
                readonly property bool here: page.chosen === modelData[0]
                objectName: "choose-" + modelData[0]
                Layout.fillWidth: true; implicitHeight: 58
                text: modelData[1]
                Accessible.role: Accessible.RadioButton
                Accessible.name: modelData[1]; Accessible.description: modelData[2]; Accessible.checked: here
                onClicked: page.pick(modelData[0])
                HoverHandler { cursorShape: Qt.PointingHandCursor }
                contentItem: Item {
                    Rectangle {
                        x: 18; width: 20; height: 20; radius: 10; anchors.verticalCenter: parent.verticalCenter
                        color: "transparent"; border.width: 2; border.color: row.here ? c.lilac : c.soft
                        Rectangle { visible: row.here; anchors.centerIn: parent; width: 10; height: 10; radius: 5; color: c.lilac }
                    }
                    Column {
                        x: 56; width: parent.width - 72; spacing: 2; anchors.verticalCenter: parent.verticalCenter
                        Text { text: row.modelData[1]; color: c.ink; font.family: c.text; font.pixelSize: 16; font.weight: Font.DemiBold }
                        Text { width: parent.width; elide: Text.ElideRight; text: row.modelData[2]; color: row.here ? c.mist : c.soft; font.family: c.text; font.pixelSize: 14 }
                    }
                }
                background: Rectangle { radius: 14; color: row.here ? "#2B2560" : row.hovered ? c.fill2 : c.fill; border.width: row.visualFocus ? 2 : 1; border.color: row.visualFocus ? c.white : row.here ? c.violet : c.rule }
            }
        }
    }
    Row2 {
        visible: page.chosen === "deepseek"
        label: "Your DeepSeek key"
        hint: "From platform.deepseek.com, with a little credit. Kept in Windows Credential Manager."
        Field { id: key; objectName: "key"; Layout.fillWidth: true; echoMode: TextInput.Password; placeholderText: page.p && page.p.hasKey ? "Saved. Paste a new key to replace it" : "Paste your key"; onAccepted: page.start() }
    }
    Text { visible: page.p !== null; Layout.fillWidth: true; text: page.p ? page.p.privacy : ""; color: c.mist; font.family: c.text; font.pixelSize: 14; lineHeight: 1.25; wrapMode: Text.WordWrap }
    Rectangle {
        visible: page.result !== ""; Layout.fillWidth: true; radius: 12; implicitHeight: note.implicitHeight + 24; color: c.coral
        Text { id: note; objectName: "note"; x: 14; y: 12; width: parent.width - 28; text: page.result; textFormat: Text.PlainText; color: c.ink; font.family: c.text; font.pixelSize: 15; wrapMode: Text.WordWrap }
    }
    RowLayout {
        spacing: 10
        Btn { objectName: "start"; strong: true; enabled: page.p !== null && !page.testing; text: page.testing ? "Checking" : page.p ? "Use " + (page.chosen === "local" ? "this PC" : page.p.name) : "Pick one above"; onClicked: page.start() }
        Btn { objectName: "others"; text: "Use Claude, OpenAI or another"; onClicked: page.others() }
        Btn { objectName: "later"; text: "Later"; onClicked: page.finished() }
    }
}
