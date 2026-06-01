import { useState, useEffect } from "react";
import ApiKeyGate from "./components/ApiKeyGate";
import OpenAIKeyGate from "./components/OpenAIKeyGate";
import UploadView from "./views/UploadView";
import ProcessingView from "./views/ProcessingView";
import ChatView from "./views/ChatView";
import { getConfig, saveOpenAIKey } from "./api";

export const MODELS = ["gpt-4o-mini", "gpt-4o", "gpt-5.5"];

export default function App() {
  const [config, setConfig] = useState(null); // null = still loading
  const [apiKey, setApiKey] = useState(() => localStorage.getItem("api_key") ?? "");
  const [openaiKey, setOpenaiKey] = useState(() => localStorage.getItem("openai_key") ?? "");
  const [view, setView] = useState("upload");
  const [jobId, setJobId] = useState(null);
  const [jobData, setJobData] = useState(null);
  const [pipelineModels, setPipelineModels] = useState({
    summarize: "gpt-5.5",
    topic: "gpt-4o-mini",
    frame_caption: "gpt-4o",
    frame_reconcile: "gpt-4o-mini",
  });
  const [qaModel, setQaModel] = useState("gpt-4o-mini");

  useEffect(() => {
    getConfig()
      .then((cfg) => {
        setConfig(cfg);
        // Local installs don't require a backend API key — auto-satisfy the gate
        if (!cfg.requires_api_key && !apiKey) {
          const local = "local";
          localStorage.setItem("api_key", local);
          setApiKey(local);
        }
      })
      .catch(() => {
        setConfig({ requires_api_key: false, openai_key_saved: false });
      });
  }, []);

  async function handleSaveOpenAIKey(key) {
    localStorage.setItem("openai_key", key);
    setOpenaiKey(key);
    try {
      await saveOpenAIKey(key);
    } catch (_) {
      // Don't block the user if backend persistence fails
    }
  }

  function handleUploaded(id) {
    setJobId(id);
    setView("processing");
  }

  function handleReady(data) {
    setJobData(data);
    setView("chat");
  }

  function handleReset() {
    setJobId(null);
    setJobData(null);
    setView("upload");
  }

  // Wait for config before rendering any gate or view
  if (config === null) return <div className="min-h-screen bg-gray-50" />;

  const openAIKeyReady = openaiKey || config.openai_key_saved;

  return (
    <>
      {!apiKey && <ApiKeyGate onSave={setApiKey} />}
      {apiKey && !openAIKeyReady && <OpenAIKeyGate onSave={handleSaveOpenAIKey} />}
      {view === "upload" && (
        <UploadView
          onUploaded={handleUploaded}
          pipelineModels={pipelineModels}
          setPipelineModels={setPipelineModels}
        />
      )}
      {view === "processing" && <ProcessingView jobId={jobId} onReady={handleReady} />}
      {view === "chat" && (
        <ChatView
          jobId={jobId}
          jobData={jobData}
          onReset={handleReset}
          qaModel={qaModel}
          setQaModel={setQaModel}
        />
      )}
    </>
  );
}
