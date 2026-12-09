import { appendDictation, formatSeconds, SPEECH_LANGUAGE } from "./dictationText.ts";

describe("appendDictation", () => {
  it("fills an empty draft and adds to a written one with a space", () => {
    expect(appendDictation("", "  Rome in May. ", 100)).toBe("Rome in May.");
    expect(appendDictation("Hotels:  ", "quiet ones", 100)).toBe("Hotels: quiet ones");
  });

  it("keeps a new line the user started", () => {
    expect(appendDictation("First line\n", "second line", 100)).toBe("First line\nsecond line");
  });

  it("ignores an empty text and cuts to the message limit", () => {
    expect(appendDictation("draft", "   ", 100)).toBe("draft");
    expect(appendDictation("12345", "67890", 8)).toBe("12345 67");
  });
});

describe("formatSeconds", () => {
  it("shows minutes and seconds", () => {
    expect(formatSeconds(0)).toBe("0:00");
    expect(formatSeconds(9.9)).toBe("0:09");
    expect(formatSeconds(60)).toBe("1:00");
    expect(formatSeconds(75)).toBe("1:15");
  });
});

describe("SPEECH_LANGUAGE", () => {
  it("maps the PL | EN switch to the languages of Azure AI Speech", () => {
    expect(SPEECH_LANGUAGE).toEqual({ pl: "pl-PL", en: "en-US" });
  });
});
