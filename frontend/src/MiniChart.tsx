import { ColorType, createChart } from "lightweight-charts";
import { useEffect, useRef } from "react";

export type Candle = {
  time: string | number;
  open: number;
  high: number;
  low: number;
  close: number;
  volume?: number;
};

export function MiniChart({
  candles,
  variant = "light",
}: {
  candles: Candle[];
  variant?: "light" | "dark";
}) {
  const ref = useRef<HTMLDivElement>(null);

  useEffect(() => {
    const el = ref.current;
    if (!el || candles.length === 0) return;

    const isDark = variant === "dark";
    const chart = createChart(el, {
      width: el.clientWidth,
      height: 320,
      layout: {
        background: { type: ColorType.Solid, color: isDark ? "#1e1e1e" : "#fafafa" },
        textColor: isDark ? "#c4c4c4" : "#333",
      },
      grid: {
        vertLines: { color: isDark ? "#333" : "#e8e8e8" },
        horzLines: { color: isDark ? "#333" : "#e8e8e8" },
      },
      rightPriceScale: { borderVisible: false },
      timeScale: { borderVisible: false },
    });

    const series = chart.addCandlestickSeries({
      upColor: "#26a69a",
      downColor: "#ef5350",
      borderVisible: false,
      wickUpColor: "#26a69a",
      wickDownColor: "#ef5350",
    });

    const data = candles.map((c) => ({
      time: c.time.slice(0, 10) as string,
      open: c.open,
      high: c.high,
      low: c.low,
      close: c.close,
    }));
    series.setData(data as never);
    chart.timeScale().fitContent();

    const ro = new ResizeObserver(() => {
      chart.applyOptions({ width: el.clientWidth });
    });
    ro.observe(el);

    return () => {
      ro.disconnect();
      chart.remove();
    };
  }, [candles, variant]);

  if (!candles.length) {
    return (
      <p style={{ color: variant === "dark" ? "#9a9a9a" : "#888", fontSize: 13 }}>无 K 线数据</p>
    );
  }

  return <div ref={ref} style={{ width: "100%", minHeight: 320 }} />;
}
