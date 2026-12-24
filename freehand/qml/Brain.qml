import QtQuick
import QtQuick.Controls.Basic
import QtQuick.Layouts

Rectangle {
    id: page
    property var app
    property bool open: false
    property string chosen: app.settings.brain
    readonly property var p: { const l = app.providers; for (let i = 0; i < l.length; i++) if (l[i].id === chosen) return l[i]; return l[0] }
    property string result: ""
    property bool good: false
    property bool testing: false
    Theme { id: c }
    color: "transparent"
    function look(id) { chosen = id; result = ""; testing = false; key.clear(); app.loadModels(id) }
    function keep() {
        if (page.p.hasAddress && address.text.trim() !== page.p.address) app.put(page.p.id === "custom" ? "custom_url" : "cloudflare_url", address.text)
        if (key.text.trim()) { app.saveKey(page.p.id, key.text); key.clear(); app.loadModels(page.p.id) }
        if (page.p.hasModel && page.p.kind === "api" && model.text.trim() !== page.p.model) app.setModel(page.p.id, model.text)
    }
    onOpenChanged: if (open) { look(app.settings.brain); list.positionViewAtIndex(app.providers.findIndex(o => o.id === chosen), ListView.Contain) }
    Connections {
        target: page.app
        function onTested(id, ok, message) { if (id === page.chosen) { page.testing = false; page.good = ok; page.result = message } }
    }

    ListView {
        id: list
        x: 18; y: 16; width: 250; height: parent.height - 32
        clip: true; spacing: 2; model: page.app.providers.length
        boundsBehavior: Flickable.StopAtBounds
        ScrollBar.vertical: ScrollBar {}
        delegate: AbstractButton {
            id: row
            required property int index
            readonly property var one: page.app.providers[index]
            readonly property bool here: one.id === page.chosen
            readonly property string title: index === 0 ? "Ready to use" : page.app.providers[index - 1].ready && !one.ready ? "Add a provider" : ""
            width: list.width - 12; height: title ? 88 : 54
            topPadding: title ? 34 : 0; padding: 0
            onClicked: page.look(one.id)
            HoverHandler { cursorShape: Qt.PointingHandCursor }
            Accessible.name: one.name
            contentItem: Item {
                Rectangle {
                    x: 10; width: 34; height: 34; radius: 11; anchors.verticalCenter: parent.verticalCenter
                    color: Qt.hsla((0.55 + row.one.name.charCodeAt(0) * 0.037) % 0.36 + 0.5, 0.45, 0.30, 1); border.color: c.edge
                    Text { anchors.centerIn: parent; text: row.one.name.charAt(0); color: c.ink; font.family: c.display; font.pixelSize: 16; font.weight: Font.DemiBold }
                }
                Column {
                    x: 56; width: parent.width - 60; anchors.verticalCenter: parent.verticalCenter
                    Text { width: parent.width; elide: Text.ElideRight; text: row.one.name; color: c.ink; font.family: c.text; font.pixelSize: 15; font.weight: Font.DemiBold }
                    Text { text: row.one.current ? "In use" : row.one.kind === "free" || row.one.kind === "local" ? "No key needed" : row.one.hasKey ? "Key saved" : "Needs a key"; color: row.one.current ? c.green : row.here ? c.mist : c.soft; font.family: c.text; font.pixelSize: 13 }
                }
            }
            background: Item {
                Text { visible: row.title !== ""; text: row.title; x: 10; y: 8; color: c.soft; font.family: c.text; font.pixelSize: 13 }
                Glass { y: row.topPadding + 1; width: parent.width; height: parent.height - y - 1; radius: 13; lit: row.here; visible: row.here || row.hovered || row.visualFocus; color: row.here ? "#2B2560" : c.fill2 }
            }
        }
    }
    Rectangle { x: 278; y: 1; width: 1; height: parent.height - 2; color: c.rule }

    ScrollView {
        id: view
        x: 279; width: parent.width - 279; height: parent.height
        contentWidth: availableWidth
        contentHeight: col.implicitHeight + 64
        ColumnLayout {
            id: col
            x: 34; y: 30; width: view.availableWidth - 68; spacing: 18
            ColumnLayout {
                spacing: 4
                Text { text: page.p.name; color: c.ink; font.family: c.serif; font.pixelSize: 36 }
                Text { text: page.p.about; color: c.soft; font.family: c.text; font.pixelSize: 16; wrapMode: Text.WordWrap; Layout.fillWidth: true }
            }
            Row2 {
                visible: page.p.hasAddress
                label: page.p.id === "custom" ? "Address" : "Worker address"
                Field { id: address; Layout.fillWidth: true; text: page.p.address; placeholderText: page.p.id === "custom" ? "https://example.com/v1" : "https://name.account.workers.dev"; onEditingFinished: if (text.trim() !== page.p.address) page.app.put(page.p.id === "custom" ? "custom_url" : "cloudflare_url", text) }
            }
            Row2 {
                visible: page.p.needsKey
                label: "Key"
                hint: page.p.id === "custom" ? "Leave empty if the service doesn't use one." : page.p.hasKey ? "" : "Get one from " + page.p.keyFrom
                Field { id: key; Layout.fillWidth: true; echoMode: TextInput.Password; placeholderText: page.p.hasKey ? "Saved. Paste a new key to replace it" : "Paste your key"; onAccepted: page.keep() }
            }
            Row2 {
                visible: page.p.hasModel
                label: "Model"
                hint: page.p.id === "openrouter" ? "Leave empty for the free models." : ""
                Pick { visible: page.p.kind !== "api"; Layout.fillWidth: true; value: page.p.model
                    options: (page.p.models.length ? page.p.models : [page.p.model]).map(m => ({ value: m, label: m })); onPicked: v => page.app.setModel(page.p.id, v) }
                Field {
                    id: model
                    visible: page.p.kind === "api"; Layout.fillWidth: true; text: page.p.model
                    placeholderText: page.p.models.length ? "Type to search " + page.p.models.length + " models" : "Type a model name, or save a key to see the list"
                    onAccepted: page.keep()
                    onTextEdited: hits.open()
                    onPressed: if (page.p.models.length) hits.open()
                    Popup {
                        id: hits
                        readonly property var found: page.p.models.filter(m => model.text === page.p.model || m.toLowerCase().includes(model.text.trim().toLowerCase())).slice(0, 60)
                        y: model.height + 4; width: model.width; padding: 6; height: Math.min(found.length * 36 + 12, 230)
                        visible: false; closePolicy: Popup.CloseOnEscape | Popup.CloseOnPressOutsideParent
                        background: Rectangle { radius: 12; color: c.raised; border.color: c.edge }
                        contentItem: ListView {
                            clip: true; model: hits.found; ScrollBar.vertical: ScrollBar {}
                            delegate: ItemDelegate {
                                id: hit
                                required property var modelData
                                width: ListView.view.width; height: 36
                                contentItem: Text { text: hit.modelData; color: hit.hovered ? c.white : c.ink; font.family: c.text; font.pixelSize: 14; elide: Text.ElideRight; verticalAlignment: Text.AlignVCenter }
                                background: Rectangle { radius: 8; color: hit.hovered ? c.blue : "transparent" }
                                onClicked: { hits.close(); page.app.setModel(page.p.id, modelData); model.text = Qt.binding(() => page.p.model) }
                            }
                        }
                    }
                }
            }
            Toggle {
                visible: page.p.id === "deepseek"; Layout.fillWidth: true
                text: "Let DeepSeek see the screen"; detail: "It sees pictures and remembers the whole task. Turn off for a quicker, cheaper mode that only reads words."
                on: page.app.settings.deepseek_pictures; onFlipped: v => page.app.put("deepseek_pictures", v)
            }
            Row2 {
                label: "Thinking"
                Pick {
                    Layout.fillWidth: true; value: page.app.settings.effort; onPicked: v => page.app.put("effort", v)
                    options: [{ value: "off", label: "None, fastest" }, { value: "low", label: page.p.id === "deepseek" && !page.app.settings.deepseek_pictures ? "Only when it gets stuck" : "Fast" }, { value: "medium", label: "Balanced" }, { value: "high", label: "Careful, slowest" }]
                }
            }
            Text { text: page.p.privacy + (page.p.needsKey ? " Your key is kept in Windows Credential Manager." : ""); color: c.soft; font.family: c.text; font.pixelSize: 14; lineHeight: 1.25; wrapMode: Text.WordWrap; Layout.fillWidth: true }
            RowLayout {
                spacing: 10
                Btn { text: page.p.current ? "In use" : "Use " + page.p.name; strong: true; enabled: !page.p.current; onClicked: { page.keep(); page.app.put("brain", page.p.id) } }
                Btn { text: page.testing ? "Testing" : "Test it"; visible: page.p.canTest; enabled: !page.testing; onClicked: { page.keep(); page.result = ""; page.testing = true; page.app.test(page.p.id) } }
            }
            Rectangle {
                visible: page.result !== ""; Layout.fillWidth: true; radius: 12; implicitHeight: note.implicitHeight + 24
                color: page.good ? c.fill2 : c.coral
                Text { id: note; x: 14; y: 12; width: parent.width - 28; text: page.result; textFormat: Text.PlainText; color: c.ink; font.family: c.text; font.pixelSize: 15; wrapMode: Text.WordWrap }
            }
        }
    }
}
