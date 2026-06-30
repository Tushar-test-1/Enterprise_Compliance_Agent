export type Annotation = {
  type: string;
  label: string;
  url?: string | null;
  file_id?: string | null;
  quote?: string | null;
};

export type UsageInfo = {
  input_tokens: number;
  output_tokens: number;
  total_tokens: number;
};

export type Message = {
  id: string;
  role: "user" | "assistant";
  content: string;
  status: string;
  annotations: Annotation[];
  usage?: UsageInfo | null;
  created_at: string;
};

export type ConversationSummary = {
  id: string;
  title: string;
  created_at: string;
  updated_at: string;
  last_message_preview?: string | null;
};

export type ConversationDetail = ConversationSummary & {
  foundry_conversation_id: string;
  messages: Message[];
};

export type MeResponse = {
  oid: string;
  name: string;
  email?: string | null;
  scopes: string[];
};

export type AgentStatusResponse = {
  agent_id: string;
  project_endpoint: string;
  status: "ready" | "degraded";
  message: string;
};

export type RenameConversationRequest = {
  title: string;
};
