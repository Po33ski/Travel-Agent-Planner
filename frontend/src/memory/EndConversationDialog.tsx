import { useState } from "react";

import type { EndConversationResponse } from "../api/types.ts";
import { useChat } from "../chat/chatContext.ts";
import { useI18n } from "../i18n/i18nContext.ts";
import { useToasts } from "../notifications/toastContext.ts";
import { Dialog } from "../ui/Dialog.tsx";

interface EndConversationDialogProps {
  open: boolean;
  onClose: () => void;
  /** Called with the memory proposal when there is one */
  onProposal: (result: EndConversationResponse) => void;
}

/** End the conversation: save it and get a memory proposal, or close it without saving. */
export function EndConversationDialog({ open, onClose, onProposal }: EndConversationDialogProps) {
  const { t } = useI18n();
  const { state, actions } = useChat();
  const toasts = useToasts();
  const [working, setWorking] = useState(false);
  const busy = state.turn !== null;

  async function end(save: boolean) {
    setWorking(true);
    const result = await actions.endConversation(save);
    setWorking(false);
    onClose();
    if (!save || !result) return;
    if (result.proposal) onProposal(result);
    else if (result.memory_extraction_failed) toasts.showError({ code: "UNKNOWN_ERROR", message: t.end.extractionFailed });
    else toasts.showInfo(result.turns > 0 ? t.end.nothingToRemember : t.end.ended);
  }

  return (
    <Dialog
      open={open}
      onClose={onClose}
      title={t.end.title}
      footer={
        <div className="dialog__actions">
          <button type="button" className="button" onClick={() => void end(false)} disabled={working || busy}>
            {t.end.discard}
          </button>
          <button type="button" className="button button--primary" onClick={() => void end(true)} disabled={working || busy}>
            {working ? <span className="spinner" aria-hidden="true" /> : null}
            {t.end.save}
          </button>
        </div>
      }
    >
      <p>{t.end.text}</p>
      {busy ? <p className="muted">{t.end.busy}</p> : null}
    </Dialog>
  );
}
