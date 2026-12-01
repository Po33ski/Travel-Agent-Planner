import { useState } from "react";

import type { MemoryProposal } from "../api/types.ts";
import { ChatPanel } from "../chat/ChatPanel.tsx";
import { useChat } from "../chat/chatContext.ts";
import { useI18n } from "../i18n/i18nContext.ts";
import { EndConversationDialog } from "../memory/EndConversationDialog.tsx";
import { MemoryDialog } from "../memory/MemoryDialog.tsx";
import { ProposalDialog } from "../memory/ProposalDialog.tsx";
import { SidePanel } from "../panels/SidePanel.tsx";
import { Header } from "./Header.tsx";
import "./layout.css";

/** The signed-in app: header, the chat in the middle and the hotel and weather panel beside it. */
export function AppShell() {
  const { t } = useI18n();
  const { state, actions } = useChat();
  const [panelsOpen, setPanelsOpen] = useState(false);
  const [memoryOpen, setMemoryOpen] = useState(false);
  const [endOpen, setEndOpen] = useState(false);
  const [proposal, setProposal] = useState<MemoryProposal | null>(null);

  function togglePanels() {
    setPanelsOpen((open) => !open);
    actions.markPanelsSeen();
  }

  return (
    <div className="app">
      <a className="skip-link" href="#composer-input">
        {t.app.skipToChat}
      </a>
      <Header
        onOpenMemory={() => setMemoryOpen(true)}
        onEndConversation={() => setEndOpen(true)}
        canEnd={state.items.length > 0 || state.conversationId !== null}
        onTogglePanels={togglePanels}
        panelsOpen={panelsOpen}
        unseenPanels={panelsOpen ? 0 : state.unseenPanels}
      />
      <main className="workspace">
        <ChatPanel />
        <SidePanel
          open={panelsOpen}
          onClose={() => {
            setPanelsOpen(false);
            actions.markPanelsSeen();
          }}
        />
      </main>
      <MemoryDialog open={memoryOpen} onClose={() => setMemoryOpen(false)} />
      <EndConversationDialog
        open={endOpen}
        onClose={() => setEndOpen(false)}
        onProposal={(result) => setProposal(result.proposal)}
      />
      <ProposalDialog proposal={proposal} onClose={() => setProposal(null)} />
    </div>
  );
}
