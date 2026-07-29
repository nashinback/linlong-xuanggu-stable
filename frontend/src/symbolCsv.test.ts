import { describe, expect, it } from "vitest";

import { parseSymbolCsvText } from "./symbolCsv";

describe("parseSymbolCsvText", () => {
  it("parses one symbol per line", () => {
    const r = parseSymbolCsvText("AAPL\nMSFT\nGOOG\n");
    expect(r.symbols).toEqual(["AAPL", "MSFT", "GOOG"]);
  });

  it("uses first CSV column and skips header", () => {
    const r = parseSymbolCsvText("Symbol,Name\nAAPL,Apple\nTSLA,Tesla\n");
    expect(r.symbols).toEqual(["AAPL", "TSLA"]);
  });

  it("dedupes symbols", () => {
    const r = parseSymbolCsvText("AAPL\naapl\nAAPL\n");
    expect(r.symbols).toEqual(["AAPL"]);
    expect(r.skipped).toBeGreaterThan(0);
  });
});
