import { BACKEND_ERROR_CODES, CLIENT_ERROR_CODES } from "../api/types.ts";
import { en } from "./en.ts";
import { pl } from "./pl.ts";

function keyPaths(value: unknown, prefix = ""): string[] {
  if (typeof value !== "object" || value === null || Array.isArray(value)) return [prefix];
  return Object.entries(value).flatMap(([key, child]) => keyPaths(child, prefix ? `${prefix}.${key}` : key));
}

describe("translations", () => {
  it("Polish and English have the same keys", () => {
    expect(keyPaths(en).sort()).toEqual(keyPaths(pl).sort());
  });

  it("translate every error code of the back end and of the front end", () => {
    for (const code of [...BACKEND_ERROR_CODES, ...CLIENT_ERROR_CODES]) {
      expect(pl.errors[code], code).toBeTruthy();
      expect(en.errors[code], code).toBeTruthy();
    }
  });

  it("use Polish plural forms", () => {
    expect(pl.hotels.count(1)).toBe("1 hotel");
    expect(pl.hotels.count(3)).toBe("3 hotele");
    expect(pl.hotels.count(5)).toBe("5 hoteli");
    expect(pl.hotels.count(22)).toBe("22 hotele");
    expect(pl.hotels.reviews(812)).toBe("812 opinii");
    expect(en.hotels.reviews(1)).toBe("1 review");
    expect(en.hotels.reviews(2)).toBe("2 reviews");
  });

  it("have the same number of example requests", () => {
    expect(en.chat.examples).toHaveLength(pl.chat.examples.length);
  });
});
