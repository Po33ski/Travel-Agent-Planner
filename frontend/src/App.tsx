import { AuthGate } from "./auth/AuthGate.tsx";
import { useAuth } from "./auth/authContext.ts";
import { AuthProvider } from "./auth/AuthProvider.tsx";
import { ChatProvider } from "./chat/ChatProvider.tsx";
import { I18nProvider } from "./i18n/I18nProvider.tsx";
import { AppShell } from "./layout/AppShell.tsx";
import { ToastProvider } from "./notifications/ToastProvider.tsx";
import { DictationProvider } from "./speech/DictationProvider.tsx";

export function App() {
  return (
    <I18nProvider>
      <ToastProvider>
        <AuthProvider>
          <AuthGate>
            <SignedInApp />
          </AuthGate>
        </AuthProvider>
      </ToastProvider>
    </I18nProvider>
  );
}

function SignedInApp() {
  const { state } = useAuth();
  // A new chat state per user: nothing of one account's conversation is shown to another
  return (
    <ChatProvider key={state.user?.user_id}>
      <DictationProvider>
        <AppShell />
      </DictationProvider>
    </ChatProvider>
  );
}
