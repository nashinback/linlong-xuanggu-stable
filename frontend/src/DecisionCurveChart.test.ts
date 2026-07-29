import { describe, expect, it } from "vitest";

import {
  buildJueceTvSignalOverlays,
  juecePinePlotcharMarkers,
} from "./DecisionCurveChart";

const L = { B: 36, A: 44, S: 56, C: 71 } as const;

describe("DecisionCurveChart crossover marker priority", () => {
  it("keeps only B when B and A cross on same bar", () => {
    const data = [
      { time: "2025-06-05", value: 35 },
      { time: "2025-06-06", value: 46 },
    ];

    const overlays = buildJueceTvSignalOverlays(data, L);
    expect(overlays).toHaveLength(1);
    expect(overlays[0]?.letter).toBe("B");

    const markers = juecePinePlotcharMarkers(data, L);
    expect(markers).toHaveLength(1);
    expect(markers[0]?.text).toBe("B");
    expect(markers[0]?.position).toBe("belowBar");
  });

  it("keeps only C when S and C cross on same bar", () => {
    const data = [
      { time: "2025-06-05", value: 72 },
      { time: "2025-06-06", value: 50 },
    ];

    const overlays = buildJueceTvSignalOverlays(data, L);
    expect(overlays).toHaveLength(1);
    expect(overlays[0]?.letter).toBe("C");

    const markers = juecePinePlotcharMarkers(data, L);
    expect(markers).toHaveLength(1);
    expect(markers[0]?.text).toBe("C");
    expect(markers[0]?.position).toBe("aboveBar");
  });
});
