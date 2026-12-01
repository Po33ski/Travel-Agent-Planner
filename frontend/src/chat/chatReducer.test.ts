import type { HotelsPanel, StreamEvent } from "../api/types.ts";
import { chatReducer, INITIAL_CHAT_STATE, type ChatAction, type ChatState } from "./chatReducer.ts";

const hotels = (recommended: boolean): HotelsPanel => ({
  id: "p1",
  kind: "hotels",
  city: "Rome",
  preferences: null,
  note: null,
  hotels: [
    {
      name: "Hotel Quiet Garden",
      type: null,
      address: null,
      rating: 4.6,
      reviews_count: 10,
      price_level: null,
      summary: null,
      reviews: [],
      allows_dogs: null,
      good_for_children: null,
      parking: [],
      website: null,
      google_maps_url: null,
      recommended,
    },
  ],
});

function run(actions: ChatAction[], state: ChatState = INITIAL_CHAT_STATE): ChatState {
  return actions.reduce(chatReducer, state);
}

const event = (value: StreamEvent, eventId: number): ChatAction => ({ type: "event", event: value, eventId });

describe("chatReducer", () => {
  it("runs a whole turn: message, status, specialists, panel, reply, done", () => {
    const state = run([
      // As in ChatProvider: the message first, then the conversation it opens
      { type: "messageSent", id: "m1", text: "Hotels in Rome" },
      { type: "conversationStarted", conversationId: "c1", memoryLoaded: true },
      event({ type: "turn_started", conversation_id: "c1", turn_id: "t1" }, 1),
      event({ type: "status", stage: "thinking", specialist: null }, 2),
      event({ type: "status", stage: "specialist_started", specialist: "hotel" }, 3),
      event({ type: "panel", panel: hotels(false) }, 4),
    ]);
    expect(state.turn).toMatchObject({ turnId: "t1", stage: "thinking", specialists: ["hotel"], lastEventId: 4 });
    expect(state.unseenPanels).toBe(1);
    expect(state.items.map((item) => item.kind)).toEqual(["notice", "user"]);
    expect(state.items[1]).toMatchObject({ state: "sent" });

    const finished = run(
      [
        event({ type: "status", stage: "specialist_finished", specialist: "hotel" }, 5),
        event(
          { type: "reply", turn_id: "t1", kind: "answer", text: "Stay at Hotel Quiet Garden.", panels: [hotels(true)], warnings: [] },
          6,
        ),
        event({ type: "done", turn_id: "t1", status: "completed" }, 7),
      ],
      state,
    );
    expect(finished.turn).toBeNull();
    expect(finished.items.at(-1)).toMatchObject({ kind: "assistant", text: "Stay at Hotel Quiet Garden." });
    // The reply's version of the panel replaces the streamed one (recommended flag)
    expect(finished.panels).toHaveLength(1);
    expect((finished.panels[0] as HotelsPanel).hotels[0]!.recommended).toBe(true);
  });

  it("marks the message failed on an error event and allows a resend", () => {
    const failed = run([
      { type: "messageSent", id: "m1", text: "boom" },
      event({ type: "turn_started", conversation_id: "c1", turn_id: "t1" }, 1),
      event({ type: "error", error: { code: "AGENT_FAILED", message: "x", request_id: "r", details: null } }, 2),
      event({ type: "done", turn_id: "t1", status: "failed" }, 3),
    ]);
    expect(failed.items[0]).toMatchObject({ kind: "user", state: "failed" });
    expect(failed.turn).toBeNull();

    const resent = chatReducer(failed, { type: "messageResent", id: "m1" });
    expect(resent.items[0]).toMatchObject({ state: "sending" });
    expect(resent.turn?.userMessageId).toBe("m1");
  });

  it("tracks a subagent question until it is answered", () => {
    const asked = run([
      { type: "messageSent", id: "m1", text: "hi" },
      event({ type: "question", question_id: "q1", specialist: "hotel", question: "Quiet?", expires_at: "2030-01-01T00:00:00Z" }, 1),
    ]);
    expect(asked.items.at(-1)).toMatchObject({ kind: "question", state: "open" });
    const answered = chatReducer(asked, { type: "questionAnswered", questionId: "q1", answer: "Yes" });
    expect(answered.items.at(-1)).toMatchObject({ state: "answered", answer: "Yes" });
    const closed = chatReducer(answered, event({ type: "question_closed", question_id: "q1", reason: "answered" }, 2));
    expect(closed.items.at(-1)).toMatchObject({ state: "answered", answer: "Yes" });
  });

  it("adds a notice when a turn is cancelled", () => {
    const state = run([
      { type: "messageSent", id: "m1", text: "slow" },
      event({ type: "done", turn_id: "t1", status: "cancelled" }, 1),
    ]);
    expect(state.items.at(-1)).toMatchObject({ kind: "notice", notice: "cancelled" });
    expect(state.items[0]).toMatchObject({ state: "sent" });
  });

  it("forgets the conversation when it expired on the server", () => {
    const state = run([
      { type: "conversationStarted", conversationId: "c1", memoryLoaded: false },
      { type: "messageSent", id: "m1", text: "hi" },
      { type: "conversationExpired", noticeId: "n1" },
    ]);
    expect(state.conversationId).toBeNull();
    expect(state.turn).toBeNull();
    expect(state.items[0]).toMatchObject({ state: "failed" });
    expect(state.items.at(-1)).toMatchObject({ notice: "conversationExpired" });
  });

  it("does not add the same reply or question twice (a replayed stream)", () => {
    const reply = event({ type: "reply", turn_id: "t1", kind: "answer", text: "x", panels: [], warnings: [] }, 1);
    const state = run([{ type: "messageSent", id: "m1", text: "hi" }, reply, reply]);
    expect(state.items.filter((item) => item.kind === "assistant")).toHaveLength(1);
  });
});
