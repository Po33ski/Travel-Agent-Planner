import { render, screen } from "@testing-library/react";
import userEvent from "@testing-library/user-event";

import { I18nProvider } from "../i18n/I18nProvider.tsx";
import type { QuestionItem } from "./chatReducer.ts";
import { QuestionCard } from "./QuestionCard.tsx";

const question: QuestionItem = {
  kind: "question",
  id: "q1",
  specialist: "hotel",
  question: "Quiet or central?",
  expiresAt: new Date(Date.now() + 120_000).toISOString(),
  state: "open",
  answer: null,
};

function renderCard(item: QuestionItem, onAnswer = vi.fn().mockResolvedValue(true)) {
  window.localStorage.setItem("travel-planner.v1.language", JSON.stringify("en"));
  render(
    <I18nProvider>
      <QuestionCard question={item} onAnswer={onAnswer} />
    </I18nProvider>,
  );
  return onAnswer;
}

describe("QuestionCard", () => {
  afterEach(() => window.localStorage.clear());

  it("sends the typed answer", async () => {
    const user = userEvent.setup();
    const onAnswer = renderCard(question);
    expect(screen.getByText("Question from the specialist: Hotels")).toBeInTheDocument();
    await user.type(screen.getByRole("textbox", { name: "Your answer" }), "Quiet, please{Enter}");
    expect(onAnswer).toHaveBeenCalledWith("q1", "Quiet, please");
  });

  it("skips the question with null", async () => {
    const user = userEvent.setup();
    const onAnswer = renderCard(question);
    await user.click(screen.getByRole("button", { name: "Skip" }));
    expect(onAnswer).toHaveBeenCalledWith("q1", null);
  });

  it("shows a closed question without the form", () => {
    renderCard({ ...question, state: "answered", answer: "Quiet" });
    expect(screen.queryByRole("textbox")).not.toBeInTheDocument();
    // <q> adds the quotation marks with CSS, so they are not part of the text
    expect(screen.getByText(/Answered/)).toHaveTextContent("Answered: Quiet");
  });
});
