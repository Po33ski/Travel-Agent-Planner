import { createContext, use } from "react";

import type { EndConversationResponse } from "../api/types.ts";
import type { ChatState } from "./chatReducer.ts";

export interface ChatActions {
  sendMessage: (text: string) => Promise<void>;
  resendMessage: (messageId: string) => Promise<void>;
  stopTurn: () => Promise<void>;
  /** null skips the question */
  answerQuestion: (questionId: string, answer: string | null) => Promise<boolean>;
  /** save: true saves the chat and returns the memory proposal; false discards it */
  endConversation: (save: boolean) => Promise<EndConversationResponse | null>;
  markPanelsSeen: () => void;
}

export interface ChatContextValue {
  state: ChatState;
  actions: ChatActions;
}

export const ChatContext = createContext<ChatContextValue | null>(null);

export function useChat(): ChatContextValue {
  const value = use(ChatContext);
  if (!value) throw new Error("useChat() must be used inside <ChatProvider>");
  return value;
}
