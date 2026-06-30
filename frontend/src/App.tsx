import {
  type CSSProperties,
  type FormEvent,
  type KeyboardEvent,
  type ReactNode,
  startTransition,
  useEffect,
  useMemo,
  useRef,
  useState
} from "react";
import { useMsal } from "@azure/msal-react";
import type { AccountInfo } from "@azure/msal-browser";
import { AnimatePresence, motion } from "framer-motion";
import {
  Bot,
  Check,
  Copy,
  Download,
  LogOut,
  MoreHorizontal,
  Moon,
  PanelLeft,
  Pencil,
  Plus,
  Search,
  Send,
  ShieldCheck,
  Sparkles,
  Square,
  Sun,
  Trash2,
  User,
  WandSparkles
} from "lucide-react";
import { loginRequest } from "./auth/msal";
import {
  createConversation,
  deleteAllConversations,
  deleteConversation,
  fetchAgentStatus,
  fetchConversation,
  fetchConversations,
  fetchMe,
  renameConversation,
  streamConversationMessage
} from "./lib/api";
import type {
  AgentStatusResponse,
  ConversationDetail,
  ConversationSummary,
  MeResponse,
  Message
} from "./types";

const STARTERS = [
  "Summarize our key compliance risks for this quarter.",
  "Draft a response plan for a vendor security incident.",
  "Compare DPDP, GDPR, and ISO obligations for employee data."
];

const THEME_OPTIONS = ["system", "light", "dark"] as const;
type ThemeMode = (typeof THEME_OPTIONS)[number];

function formatTime(value: string) {
  return new Intl.DateTimeFormat(undefined, {
    month: "short",
    day: "numeric",
    hour: "numeric",
    minute: "2-digit"
  }).format(new Date(value));
}

function createPendingAssistantMessage(): Message {
  return {
    id: crypto.randomUUID(),
    role: "assistant",
    content: "",
    status: "streaming",
    annotations: [],
    created_at: new Date().toISOString(),
    usage: null
  };
}

function detectTheme(mode: ThemeMode) {
  if (mode !== "system") {
    return mode;
  }
  return window.matchMedia("(prefers-color-scheme: dark)").matches ? "dark" : "light";
}

function IconButton({
  label,
  children,
  onClick,
  disabled,
  type = "button"
}: {
  label: string;
  children: ReactNode;
  onClick?: () => void;
  disabled?: boolean;
  type?: "button" | "submit";
}) {
  return (
    <button aria-label={label} className="icon-button" disabled={disabled} onClick={onClick} title={label} type={type}>
      {children}
    </button>
  );
}

function PremiumBackdrop() {
  return (
    <div className="premium-backdrop" aria-hidden="true">
      <div className="mesh-gradient" />
      <div className="grid-overlay" />
      <div className="noise-overlay" />
      <svg className="energy-lines" viewBox="0 0 1200 900" preserveAspectRatio="none">
        <motion.path
          d="M120 880 C 260 640, 180 500, 420 360 S 740 250, 910 90"
          stroke="url(#lineGlow)"
          strokeWidth="2"
          fill="none"
          initial={{ pathLength: 0, opacity: 0 }}
          animate={{ pathLength: 1, opacity: 0.7 }}
          transition={{ duration: 3.6, ease: "easeInOut" }}
        />
        <motion.path
          d="M1070 850 C 850 720, 920 550, 650 460 S 470 240, 270 80"
          stroke="url(#lineGlow2)"
          strokeWidth="1.5"
          fill="none"
          initial={{ pathLength: 0, opacity: 0 }}
          animate={{ pathLength: 1, opacity: 0.45 }}
          transition={{ duration: 4.2, delay: 0.4, ease: "easeInOut" }}
        />
        <defs>
          <linearGradient id="lineGlow" x1="0" x2="1">
            <stop offset="0%" stopColor="#6ee7f8" stopOpacity="0" />
            <stop offset="50%" stopColor="#6ee7f8" />
            <stop offset="100%" stopColor="#b7f7ff" stopOpacity="0" />
          </linearGradient>
          <linearGradient id="lineGlow2" x1="0" x2="1">
            <stop offset="0%" stopColor="#a7f3d0" stopOpacity="0" />
            <stop offset="50%" stopColor="#60a5fa" />
            <stop offset="100%" stopColor="#a7f3d0" stopOpacity="0" />
          </linearGradient>
        </defs>
      </svg>
      {Array.from({ length: 18 }).map((_, index) => (
        <span key={index} className="particle" style={{ "--i": index } as CSSProperties} />
      ))}
    </div>
  );
}

function ThinkingIndicator() {
  return (
    <span className="thinking-indicator" aria-label="Agent thinking">
      <span />
      <span />
      <span />
    </span>
  );
}

export default function App() {
  const { instance, accounts } = useMsal();
  const account = useMemo(() => {
    if (instance.getActiveAccount()) {
      return instance.getActiveAccount()!;
    }
    if (accounts.length === 1) {
      return accounts[0];
    }
    return accounts[0];
  }, [accounts, instance]);

  const [me, setMe] = useState<MeResponse | null>(null);
  const [conversations, setConversations] = useState<ConversationSummary[]>([]);
  const [activeConversation, setActiveConversation] = useState<ConversationDetail | null>(null);
  const [agentStatus, setAgentStatus] = useState<AgentStatusResponse | null>(null);
  const [draft, setDraft] = useState("");
  const [status, setStatus] = useState<"idle" | "loading" | "streaming">("idle");
  const [error, setError] = useState<string | null>(null);
  const [filter, setFilter] = useState("");
  const [renameValue, setRenameValue] = useState("");
  const [renameTargetId, setRenameTargetId] = useState<string | null>(null);
  const [renameDraft, setRenameDraft] = useState("");
  const [sidebarOpen, setSidebarOpen] = useState(true);
  const [spotlight, setSpotlight] = useState({ x: 50, y: 50 });
  const [theme, setTheme] = useState<ThemeMode>(() => {
    const stored = window.localStorage.getItem("eca-theme");
    return THEME_OPTIONS.includes(stored as ThemeMode) ? (stored as ThemeMode) : "dark";
  });
  const [copiedMessageId, setCopiedMessageId] = useState<string | null>(null);
  const [menuConversationId, setMenuConversationId] = useState<string | null>(null);

  const streamControllerRef = useRef<AbortController | null>(null);
  const messagesEndRef = useRef<HTMLDivElement | null>(null);
  const messageListRef = useRef<HTMLDivElement | null>(null);
  const shouldAutoScrollRef = useRef(true);
  const streamStartMessageIdRef = useRef<string | null>(null);
  const bootRequestIdRef = useRef(0);
  const activeConversationIdRef = useRef<string | null>(null);
  const hasFetchedStatusRef = useRef(false);

  const filteredConversations = useMemo(() => {
    const normalized = filter.trim().toLowerCase();
    if (!normalized) {
      return conversations;
    }
    return conversations.filter((conversation) =>
      `${conversation.title} ${conversation.last_message_preview ?? ""}`
        .toLowerCase()
        .includes(normalized)
    );
  }, [conversations, filter]);

  useEffect(() => {
    const applied = detectTheme(theme);
    document.documentElement.dataset.theme = applied;
    window.localStorage.setItem("eca-theme", theme);
  }, [theme]);

  useEffect(() => {
    const onPointerMove = (event: PointerEvent) => {
      setSpotlight({
        x: (event.clientX / window.innerWidth) * 100,
        y: (event.clientY / window.innerHeight) * 100
      });
    };
    window.addEventListener("pointermove", onPointerMove);
    return () => window.removeEventListener("pointermove", onPointerMove);
  }, []);

  useEffect(() => {
    void instance.handleRedirectPromise().catch((reason) => {
      setError(reason instanceof Error ? reason.message : "Authentication failed.");
    });
  }, [instance]);

  useEffect(() => {
    activeConversationIdRef.current = activeConversation?.id ?? null;
  }, [activeConversation?.id]);

  useEffect(() => {
    const onPointerDown = (event: PointerEvent) => {
      const target = event.target as HTMLElement | null;
      if (!target?.closest(".conversation-row-actions")) {
        setMenuConversationId(null);
      }
    };
    window.addEventListener("pointerdown", onPointerDown);
    return () => window.removeEventListener("pointerdown", onPointerDown);
  }, []);

  const accountKey = account?.homeAccountId ?? account?.localAccountId ?? account?.username ?? "";

  useEffect(() => {
    if (!account) {
      setMe(null);
      setConversations([]);
      setActiveConversation(null);
      setAgentStatus(null);
      return;
    }

    const requestId = ++bootRequestIdRef.current;

    startTransition(() => {
      void (async () => {
        try {
          const [meData, conversationsData] = await Promise.all([
            fetchMe(instance, account),
            fetchConversations(instance, account)
          ]);

          if (requestId !== bootRequestIdRef.current) {
            return;
          }

          setMe(meData);
          setConversations(conversationsData);

          const preferredConversationId = activeConversationIdRef.current;
          const targetConversationId =
            preferredConversationId &&
            conversationsData.some((conversation) => conversation.id === preferredConversationId)
              ? preferredConversationId
              : conversationsData[0]?.id;

          if (targetConversationId) {
            const detail = await fetchConversation(instance, account, targetConversationId);
            if (requestId !== bootRequestIdRef.current) {
              return;
            }
            setActiveConversation(detail);
            setRenameValue(detail.title);
          } else {
            setActiveConversation(null);
            setRenameValue("");
          }

          if (!hasFetchedStatusRef.current) {
            hasFetchedStatusRef.current = true;
            void fetchAgentStatus(instance, account)
              .then((statusData) => {
                if (requestId === bootRequestIdRef.current) {
                  setAgentStatus(statusData);
                }
              })
              .catch(() => {
                // Status probe should not break chat boot flow.
              });
          }
        } catch (reason) {
          if (requestId === bootRequestIdRef.current) {
            setError(reason instanceof Error ? reason.message : "Unable to load the chatbot.");
          }
        }
      })();
    });
  }, [accountKey, instance]);

  useEffect(() => {
    const list = messageListRef.current;
    if (!list) {
      return;
    }

    const onScroll = () => {
      const gapFromBottom = list.scrollHeight - list.scrollTop - list.clientHeight;
      shouldAutoScrollRef.current = gapFromBottom < 96;
    };

    onScroll();
    list.addEventListener("scroll", onScroll, { passive: true });
    return () => list.removeEventListener("scroll", onScroll);
  }, []);

  useEffect(() => {
    if (streamStartMessageIdRef.current) {
      const target = document.getElementById(`msg-${streamStartMessageIdRef.current}`);
      if (target) {
        target.scrollIntoView({ behavior: "smooth", block: "start" });
        streamStartMessageIdRef.current = null;
      }
    }
  }, [activeConversation?.messages.length]);

  useEffect(() => {
    if (shouldAutoScrollRef.current) {
      messagesEndRef.current?.scrollIntoView({ behavior: "smooth", block: "end" });
    }
  }, [activeConversation?.messages, status]);

  async function refreshConversationList(activeAccount: AccountInfo) {
    const updated = await fetchConversations(instance, activeAccount);
    setConversations(updated);
    return updated;
  }

  async function handleLogin() {
    const active = instance.getActiveAccount();
    if (active) {
      return;
    }
    await instance.loginRedirect(loginRequest);
  }

  async function handleLogout() {
    streamControllerRef.current?.abort();
    await instance.logoutRedirect({
      account: account ?? undefined,
      postLogoutRedirectUri: window.location.origin
    });
  }

  async function openConversation(conversationId: string) {
    if (!account) {
      return;
    }
    setStatus("loading");
    setError(null);
    try {
      const detail = await fetchConversation(instance, account, conversationId);
      setActiveConversation(detail);
      setRenameValue(detail.title);
      setMenuConversationId(null);
    } catch (reason) {
      setError(reason instanceof Error ? reason.message : "Unable to open the conversation.");
    } finally {
      setStatus("idle");
    }
  }

  async function handleCreateConversation(seedTitle?: string, showLoading = true) {
    if (!account) {
      return null;
    }
    if (showLoading) {
      setStatus("loading");
    }
    setError(null);
    try {
      const detail = await createConversation(instance, account, seedTitle);
      setActiveConversation(detail);
      setRenameValue(detail.title);
      await refreshConversationList(account);
      return detail;
    } catch (reason) {
      setError(reason instanceof Error ? reason.message : "Unable to create a conversation.");
      return null;
    } finally {
      if (showLoading) {
        setStatus("idle");
      }
    }
  }

  async function handleRenameConversation() {
    if (!account || !activeConversation) {
      return;
    }
    const nextTitle = renameValue.trim();
    if (!nextTitle) {
      return;
    }
    try {
      const detail = await renameConversation(instance, account, activeConversation.id, {
        title: nextTitle
      });
      setActiveConversation(detail);
      setConversations((current) =>
        current.map((conversation) =>
          conversation.id === detail.id ? { ...conversation, title: detail.title } : conversation
        )
      );
    } catch (reason) {
      setError(reason instanceof Error ? reason.message : "Unable to rename the conversation.");
    }
  }

  async function handleRenameConversationFromList(conversationId: string, currentTitle: string) {
    if (!account) {
      return;
    }

    const nextTitle = window.prompt("Rename conversation", currentTitle)?.trim();
    if (!nextTitle) {
      return;
    }

    try {
      const detail = await renameConversation(instance, account, conversationId, {
        title: nextTitle
      });
      setConversations((current) =>
        current.map((conversation) =>
          conversation.id === detail.id ? { ...conversation, title: detail.title } : conversation
        )
      );
      if (activeConversation?.id === conversationId) {
        setActiveConversation(detail);
        setRenameValue(detail.title);
      }
    } catch (reason) {
      setError(reason instanceof Error ? reason.message : "Unable to rename the conversation.");
    } finally {
      setMenuConversationId(null);
    }
  }

  async function handleDeleteConversation(conversationId: string) {
    if (!account || !window.confirm("Delete this conversation?")) {
      return;
    }
    try {
      await deleteConversation(instance, account, conversationId);
      const updated = await refreshConversationList(account);
      if (activeConversation?.id === conversationId) {
        if (updated[0]) {
          await openConversation(updated[0].id);
        } else {
          setActiveConversation(null);
          setRenameValue("");
        }
      }
    } catch (reason) {
      setError(reason instanceof Error ? reason.message : "Unable to delete the conversation.");
    } finally {
      setMenuConversationId(null);
    }
  }

  async function handleDeleteAllConversations() {
    if (!account || !window.confirm("Delete every saved conversation?")) {
      return;
    }
    try {
      await deleteAllConversations(instance, account);
      setConversations([]);
      setActiveConversation(null);
      setRenameValue("");
    } catch (reason) {
      setError(reason instanceof Error ? reason.message : "Unable to delete all conversations.");
    }
  }

  function beginConversationRename(conversationId: string, currentTitle: string) {
    setMenuConversationId(null);
    setRenameTargetId(conversationId);
    setRenameDraft(currentTitle);
  }

  async function commitConversationRename(conversationId: string) {
    if (!account || !renameDraft.trim()) {
      setRenameTargetId(null);
      return;
    }
    const nextTitle = renameDraft.trim();
    try {
      const detail = await renameConversation(instance, account, conversationId, {
        title: nextTitle
      });
      setConversations((current) =>
        current.map((conversation) =>
          conversation.id === detail.id ? { ...conversation, title: detail.title } : conversation
        )
      );
      if (activeConversation?.id === conversationId) {
        setActiveConversation(detail);
        setRenameValue(detail.title);
      }
    } catch (reason) {
      setError(reason instanceof Error ? reason.message : "Unable to rename the conversation.");
    } finally {
      setRenameTargetId(null);
      setMenuConversationId(null);
    }
  }

  async function handleSendMessage(content: string) {
    if (!account) {
      return;
    }

    const trimmed = content.trim();
    if (!trimmed) {
      return;
    }

    setDraft("");
    setError(null);

    let conversation = activeConversation;
    if (!conversation) {
      conversation = await handleCreateConversation(trimmed.slice(0, 80), false);
    }
    if (!conversation) {
      return;
    }

    const controller = new AbortController();
    streamControllerRef.current = controller;
    setStatus("streaming");

    const pendingAssistant = createPendingAssistantMessage();
    streamStartMessageIdRef.current = pendingAssistant.id;
    const userMessage: Message = {
      id: crypto.randomUUID(),
      role: "user",
      content: trimmed,
      status: "completed",
      annotations: [],
      created_at: new Date().toISOString(),
      usage: null
    };

    setActiveConversation((current) =>
      current && current.id === conversation.id
        ? {
            ...current,
            title: current.title === "New conversation" ? trimmed.slice(0, 80) : current.title,
            messages: [...current.messages, userMessage, pendingAssistant]
          }
        : current
    );

    try {
      await streamConversationMessage(
        instance,
        account,
        conversation.id,
        trimmed,
        controller.signal,
        (event) => {
          const type = String(event.type ?? "");
          setActiveConversation((current) => {
            if (!current || current.id !== conversation?.id) {
              return current;
            }

            const messages = [...current.messages];
            const assistantIndex = messages.findIndex((message) => message.id === pendingAssistant.id);
            if (assistantIndex === -1) {
              return current;
            }

            const assistantMessage = { ...messages[assistantIndex] };
            if (type === "delta") {
              assistantMessage.content += String(event.delta ?? "");
            }
            if (type === "annotations") {
              assistantMessage.annotations = [
                ...assistantMessage.annotations,
                ...((event.annotations as Message["annotations"]) ?? [])
              ];
            }
            if (type === "usage") {
              assistantMessage.usage = (event.usage as Message["usage"]) ?? null;
              assistantMessage.status = "completed";
            }
            if (type === "done" && assistantMessage.status === "streaming") {
              assistantMessage.status = "completed";
            }
            if (type === "error") {
              assistantMessage.status = "failed";
            }

            messages[assistantIndex] = assistantMessage;
            return { ...current, messages };
          });

          if (type === "error") {
            setError(String(event.message ?? "Streaming failed."));
          }
        }
      );

      setConversations((current) =>
        current.map((item) =>
          item.id === conversation!.id
            ? {
                ...item,
                title:
                  activeConversation?.title && activeConversation.title !== "New conversation"
                    ? activeConversation.title
                    : trimmed.slice(0, 80),
                updated_at: new Date().toISOString(),
                last_message_preview: trimmed.slice(0, 120)
              }
            : item
        )
      );
      void refreshConversationList(account);
    } catch (reason) {
      if ((reason as Error).name !== "AbortError") {
        setError(reason instanceof Error ? reason.message : "Unable to send your message.");
      }
    } finally {
      streamControllerRef.current = null;
      setStatus("idle");
    }
  }

  function handleSubmit(event: FormEvent<HTMLFormElement>) {
    event.preventDefault();
    void handleSendMessage(draft);
  }

  function handleCancelStream() {
    streamControllerRef.current?.abort();
    setStatus("idle");
  }

  function handleComposerKeyDown(event: KeyboardEvent<HTMLTextAreaElement>) {
    if (event.key === "Enter" && !event.shiftKey) {
      event.preventDefault();
      void handleSendMessage(draft);
    }
  }

  async function handleCopyMessage(message: Message) {
    await navigator.clipboard.writeText(message.content);
    setCopiedMessageId(message.id);
    window.setTimeout(() => setCopiedMessageId((current) => (current === message.id ? null : current)), 1200);
  }

  function handleExportConversation() {
    if (!activeConversation) {
      return;
    }
    const blob = new Blob([JSON.stringify(activeConversation, null, 2)], {
      type: "application/json"
    });
    const url = URL.createObjectURL(blob);
    const link = document.createElement("a");
    link.href = url;
    link.download = `${activeConversation.title.replace(/\s+/g, "-").toLowerCase() || "conversation"}.json`;
    link.click();
    URL.revokeObjectURL(url);
  }

  const spotlightStyle = {
    "--spotlight-x": `${spotlight.x}%`,
    "--spotlight-y": `${spotlight.y}%`
  } as CSSProperties;

  if (!account) {
    return (
      <main className="cinematic-root" style={spotlightStyle}>
        <PremiumBackdrop />
        <motion.section className="auth-stage" initial={{ opacity: 0 }} animate={{ opacity: 1 }}>
          <motion.div
            className="ai-orb"
            initial={{ scale: 0.82, opacity: 0 }}
            animate={{ scale: 1, opacity: 1 }}
            transition={{ duration: 1.2, ease: [0.16, 1, 0.3, 1] }}
          >
            <div className="orb-core" />
            <div className="orb-ring ring-a" />
            <div className="orb-ring ring-b" />
          </motion.div>
          <motion.div
            className="auth-copy"
            initial={{ y: 24, opacity: 0 }}
            animate={{ y: 0, opacity: 1 }}
            transition={{ duration: 0.8, delay: 0.2 }}
          >
            <span className="kicker"><ShieldCheck size={16} /> Enterprise Compliance Agent</span>
            <h1>Conversational Intelligence Reimagined</h1>
            <p>
              A secure AI workspace for compliance, policy, risk, and incident intelligence.
            </p>
            <div className="auth-actions">
              <button className="premium-button" onClick={handleLogin} type="button">
                <Sparkles size={18} />
                Sign in with Microsoft
              </button>
              <div className="theme-switcher">
                <IconButton label="System theme" onClick={() => setTheme("system")}>
                  <WandSparkles size={17} />
                </IconButton>
                <IconButton label="Light theme" onClick={() => setTheme("light")}>
                  <Sun size={17} />
                </IconButton>
                <IconButton label="Dark theme" onClick={() => setTheme("dark")}>
                  <Moon size={17} />
                </IconButton>
              </div>
            </div>
            {error ? <p className="error-text">{error}</p> : null}
          </motion.div>
        </motion.section>
      </main>
    );
  }

  return (
    <main className="cinematic-root" style={spotlightStyle}>
      <PremiumBackdrop />
      <motion.div
        className={`chat-workspace ${sidebarOpen ? "" : "sidebar-collapsed"}`}
        initial={{ opacity: 0, y: 18, scale: 0.985 }}
        animate={{ opacity: 1, y: 0, scale: 1 }}
        transition={{ duration: 0.7, ease: [0.16, 1, 0.3, 1] }}
      >
        <aside className="sidebar">
          <div className="brand-row">
            <div className="brand-mark"><Bot size={20} /></div>
            <div>
              <span>Enterprise</span>
              <strong>Compliance AI</strong>
            </div>
          </div>

          <button className="premium-button wide" disabled={status === "streaming"} onClick={() => void handleCreateConversation()} type="button">
            <Plus size={18} />
            New Intelligence Thread
          </button>

          <div className="search-shell">
            <Search size={16} />
            <input
              aria-label="Search conversations"
              placeholder="Search history"
              value={filter}
              onChange={(event) => setFilter(event.target.value)}
            />
          </div>

          <div className="sidebar-toolbar">
            <span>{filteredConversations.length} threads</span>
            <button className="text-button" onClick={() => void handleDeleteAllConversations()} type="button" disabled={conversations.length === 0}>
              Clear
            </button>
          </div>

          <div className="conversation-list">
            <AnimatePresence initial={false}>
              {filteredConversations.map((conversation) => (
                <motion.div
                  key={conversation.id}
                  layout
                  className={`conversation-card ${activeConversation?.id === conversation.id ? "active" : ""}`}
                  initial={{ opacity: 0, x: -12 }}
                  animate={{ opacity: 1, x: 0 }}
                  exit={{ opacity: 0, x: -12 }}
                >
                  {renameTargetId === conversation.id ? (
                    <div className="conversation-title-editor">
                      <input
                        className="conversation-title-input"
                        value={renameDraft}
                        autoFocus
                        onChange={(event) => setRenameDraft(event.target.value)}
                        onBlur={() => void commitConversationRename(conversation.id)}
                        onKeyDown={(event) => {
                          if (event.key === "Enter") {
                            event.preventDefault();
                            void commitConversationRename(conversation.id);
                          }
                          if (event.key === "Escape") {
                            setRenameTargetId(null);
                          }
                        }}
                      />
                      <small>{conversation.last_message_preview ?? "No messages yet"}</small>
                    </div>
                  ) : (
                    <button
                      className="conversation-open"
                      onClick={() => void openConversation(conversation.id)}
                      type="button"
                    >
                      <span>{conversation.title}</span>
                      <small>{conversation.last_message_preview ?? "No messages yet"}</small>
                    </button>
                  )}
                  <div
                    className={`conversation-row-actions ${
                      menuConversationId === conversation.id ? "open" : ""
                    }`}
                  >
                    <button
                      className="icon-button tiny"
                      aria-label="Conversation options"
                      aria-expanded={menuConversationId === conversation.id}
                      type="button"
                      onClick={() =>
                        setMenuConversationId((current) =>
                          current === conversation.id ? null : conversation.id
                        )
                      }
                    >
                      <MoreHorizontal size={16} />
                    </button>
                    {menuConversationId === conversation.id ? (
                      <div className="conversation-menu">
                        <button
                          type="button"
                          onClick={() => beginConversationRename(conversation.id, conversation.title)}
                        >
                          <Pencil size={14} />
                          Rename
                        </button>
                        <button
                          type="button"
                          className="danger"
                          onClick={() => void handleDeleteConversation(conversation.id)}
                        >
                          <Trash2 size={14} />
                          Delete
                        </button>
                      </div>
                    ) : null}
                  </div>
                </motion.div>
              ))}
            </AnimatePresence>
          </div>
        </aside>

        <section className="chat-panel">
          <header className="topbar">
            <div className="topbar-left">
              <IconButton label="Toggle sidebar" onClick={() => setSidebarOpen((current) => !current)}>
                <PanelLeft size={18} />
              </IconButton>
              <div>
                <span className="kicker small"><Sparkles size={14} /> Foundry Runtime</span>
                <input
                  className="title-input"
                  value={renameValue || "New intelligence thread"}
                  onChange={(event) => setRenameValue(event.target.value)}
                  onBlur={() => void handleRenameConversation()}
                  disabled={!activeConversation}
                />
              </div>
            </div>
            <div className="topbar-actions">
              <span className={`agent-pill ${agentStatus?.status === "degraded" ? "degraded" : ""}`}>
                {agentStatus?.status === "degraded" ? "Degraded" : "Ready"}
              </span>
              <IconButton label="Export conversation" onClick={handleExportConversation} disabled={!activeConversation}>
                <Download size={18} />
              </IconButton>
              <IconButton label="Delete conversation" onClick={() => activeConversation && void handleDeleteConversation(activeConversation.id)} disabled={!activeConversation}>
                <Trash2 size={18} />
              </IconButton>
              <IconButton label="Light theme" onClick={() => setTheme(theme === "dark" ? "light" : "dark")}>
                {theme === "dark" ? <Sun size={18} /> : <Moon size={18} />}
              </IconButton>
              <IconButton label="Sign out" onClick={handleLogout}>
                <LogOut size={18} />
              </IconButton>
            </div>
          </header>

          <div className="message-list" ref={messageListRef}>
            {agentStatus?.status === "degraded" ? (
              <div className="agent-warning">
                <strong>Agent configuration issue</strong>
                <span>{agentStatus.message}</span>
              </div>
            ) : null}
            {error ? <p className="error-banner">{error}</p> : null}

            {!activeConversation ? (
              <motion.div className="empty-state" initial={{ opacity: 0, y: 14 }} animate={{ opacity: 1, y: 0 }}>
                <WandSparkles size={32} />
                <h2>Start an intelligence thread</h2>
                <button className="premium-button" onClick={() => void handleCreateConversation()} type="button">
                  <Plus size={18} />
                  New chat
                </button>
              </motion.div>
            ) : activeConversation.messages.length === 0 ? (
              <motion.div className="starter-grid" initial={{ opacity: 0 }} animate={{ opacity: 1 }}>
                {STARTERS.map((starter, index) => (
                  <motion.button
                    key={starter}
                    className="starter-card"
                    onClick={() => void handleSendMessage(starter)}
                    type="button"
                    initial={{ opacity: 0, y: 16 }}
                    animate={{ opacity: 1, y: 0 }}
                    transition={{ delay: index * 0.08 }}
                  >
                    <span>0{index + 1}</span>
                    {starter}
                  </motion.button>
                ))}
              </motion.div>
            ) : null}

            <AnimatePresence initial={false}>
              {activeConversation?.messages.map((message) => (
                <motion.article
                  id={`msg-${message.id}`}
                  key={message.id}
                  className={`message-bubble ${message.role === "user" ? "user" : "assistant"}`}
                  initial={{ opacity: 0, y: 18, scale: 0.98 }}
                  animate={{ opacity: 1, y: 0, scale: 1 }}
                  exit={{ opacity: 0, y: 10 }}
                  transition={{ duration: 0.35, ease: [0.16, 1, 0.3, 1] }}
                >
                  <div className="message-meta">
                    <span>{message.role === "user" ? <User size={14} /> : <Bot size={14} />}{message.role === "user" ? "You" : "Agent"}</span>
                    <span>{formatTime(message.created_at)}</span>
                  </div>
                  <p>
                    {message.content || (message.status === "streaming" ? <ThinkingIndicator /> : "")}
                  </p>
                  {message.annotations.length > 0 ? (
                    <div className="annotation-list">
                      {message.annotations.map((annotation, index) => (
                        <a
                          key={`${annotation.label}-${index}`}
                          href={annotation.url ?? "#"}
                          target={annotation.url ? "_blank" : undefined}
                          rel={annotation.url ? "noreferrer" : undefined}
                        >
                          {annotation.label}
                        </a>
                      ))}
                    </div>
                  ) : null}
                  {message.role === "assistant" ? (
                    <div className="message-actions">
                      <IconButton label="Copy message" onClick={() => void handleCopyMessage(message)}>
                        {copiedMessageId === message.id ? <Check size={16} /> : <Copy size={16} />}
                      </IconButton>
                      {message.usage ? <small className="usage-pill">{message.usage.total_tokens} tokens</small> : null}
                    </div>
                  ) : null}
                </motion.article>
              ))}
            </AnimatePresence>
            <div ref={messagesEndRef} />
          </div>

          <form className="composer" onSubmit={handleSubmit}>
            <div className="composer-shell">
              <textarea
                placeholder="Ask about compliance, policy, risk, incidents..."
                rows={1}
                value={draft}
                onChange={(event) => setDraft(event.target.value)}
                onKeyDown={handleComposerKeyDown}
              />
              {status === "streaming" ? (
                <IconButton label="Stop streaming" onClick={handleCancelStream}>
                  <Square size={16} />
                </IconButton>
              ) : null}
              <button className="send-button" disabled={status === "streaming" || !draft.trim()} type="submit" aria-label="Send message">
                <Send size={18} />
              </button>
            </div>
          </form>
        </section>
      </motion.div>
    </main>
  );
}
