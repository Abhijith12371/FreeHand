import QtQuick
import QtQuick.Controls.Basic
import QtQuick.Layouts

Sheet {
    id: page
    property var app
    readonly property var s: app.settings
    property bool saved: false
    title: "Voice"
    Theme { id: c }
    onSChanged: saved = s.speech !== "local" && app.hasSpeechKey(s.speech)
    Component.onCompleted: saved = app.hasSpeechKey(s.speech)
    Row2 { label: "I speak"; Pick { Layout.fillWidth: true; options: page.app.languages; value: page.s.language; onPicked: v => page.app.put("language", v) } }
    Row2 {
        label: "Who turns your voice into text"
        Pick {
            Layout.fillWidth: true; value: page.s.speech; onPicked: v => page.app.put("speech", v)
            options: [{ value: "local", label: "This PC, private and offline" }, { value: "deepseek", label: "DeepSeek, uses your Brain key" }, { value: "deepgram", label: "Deepgram, lighter on this PC" }, { value: "assemblyai", label: "AssemblyAI, most accurate" }]
        }
        Text {
            Layout.fillWidth: true; wrapMode: Text.WordWrap; color: c.soft; font.family: c.text; font.pixelSize: 14; Layout.topMargin: 4
            text: ({ local: "Recordings never leave this PC.", deepseek: "While Freehand listens, recordings go to DeepSeek, which stores data in China. About ₹5 for an hour of speech.", deepgram: "While Freehand listens, recordings go to Deepgram, with a request not to keep them.",
                     assemblyai: "While Freehand listens, recordings go to AssemblyAI. On its free plan they may be kept and used to train its AI." })[page.s.speech]
        }
    }
    Row2 {
        visible: page.s.speech === "local"; label: "Speech model"; hint: "Larger ones understand better and need more of your PC."
        Pick { Layout.fillWidth: true; value: page.s.whisper_model; options: page.app.whisperModels.map(m => ({ value: m, label: m })); onPicked: v => page.app.put("whisper_model", v) }
    }
    Row2 {
        visible: page.s.speech !== "local" && page.s.speech !== "deepseek"; label: "Key"; hint: page.saved ? "" : page.s.speech === "deepgram" ? "Get one from console.deepgram.com" : "Get one from assemblyai.com/dashboard"
        RowLayout {
            spacing: 10
            Field { id: key; Layout.fillWidth: true; echoMode: TextInput.Password; placeholderText: page.saved ? "Saved. Paste a new key to replace it" : "Paste your key"; onAccepted: save.clicked() }
            Btn { id: save; text: "Save key"; enabled: key.text.trim() !== ""; onClicked: { page.app.saveKey(page.s.speech, key.text); key.clear() } }
        }
    }
    Toggle { Layout.fillWidth: true; text: "Read replies aloud"; detail: "Freehand can't hear you while it speaks."; on: page.s.speak_replies; onFlipped: v => page.app.put("speak_replies", v) }
}
