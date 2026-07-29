import { useCallback, useMemo, useRef, useState, type ReactNode } from "react";

type SimpleVirtualListProps<T> = {
  items: T[];
  rowHeight: number;
  height: number;
  overscan?: number;
  getKey: (item: T, index: number) => string;
  renderRow: (item: T, index: number) => ReactNode;
  emptyHint?: ReactNode;
  variant?: "light" | "dark";
};

/**
 * 无第三方依赖的固定行高虚拟列表：适合扫描命中上千行时保持流畅。
 */
export function SimpleVirtualList<T>({
  items,
  rowHeight,
  height,
  overscan = 6,
  getKey,
  renderRow,
  emptyHint,
  variant = "light",
}: SimpleVirtualListProps<T>) {
  const scrollRef = useRef<HTMLDivElement>(null);
  const [scrollTop, setScrollTop] = useState(0);

  const totalHeight = items.length * rowHeight;

  const { start, end } = useMemo(() => {
    if (items.length === 0) return { start: 0, end: 0 };
    const first = Math.floor(scrollTop / rowHeight);
    const visible = Math.ceil(height / rowHeight) + overscan * 2;
    const s = Math.max(0, first - overscan);
    const e = Math.min(items.length, first + visible);
    return { start: s, end: e };
  }, [height, items.length, overscan, rowHeight, scrollTop]);

  const onScroll = useCallback(() => {
    const el = scrollRef.current;
    if (!el) return;
    setScrollTop(el.scrollTop);
  }, []);

  if (items.length === 0) {
    return (
      <div
        style={{
          height,
          border: variant === "dark" ? "1px dashed #666" : "1px dashed #888",
          display: "flex",
          alignItems: "center",
          justifyContent: "center",
          fontSize: 13,
          color: variant === "dark" ? "#888" : "#888",
          background: variant === "dark" ? "#1a1a1a" : undefined,
        }}
      >
        {emptyHint ?? "暂无数据"}
      </div>
    );
  }

  return (
    <div
      ref={scrollRef}
      onScroll={onScroll}
      style={{
        height,
        overflow: "auto",
        border: variant === "dark" ? "1px solid #444" : "1px solid #ccc",
        borderRadius: 4,
        background: variant === "dark" ? "#1e1e1e" : "#fafafa",
        color: variant === "dark" ? "#eaeaea" : undefined,
      }}
    >
      <div style={{ height: totalHeight, position: "relative" }}>
        <div
          style={{
            position: "absolute",
            left: 0,
            right: 0,
            top: start * rowHeight,
          }}
        >
          {items.slice(start, end).map((item, i) => {
            const index = start + i;
            return (
              <div
                key={getKey(item, index)}
                style={{
                  height: rowHeight,
                  boxSizing: "border-box",
                  borderBottom: variant === "dark" ? "1px solid #333" : "1px solid #eee",
                  display: "flex",
                  alignItems: "center",
                  fontSize: 12,
                  padding: "0 8px",
                }}
              >
                {renderRow(item, index)}
              </div>
            );
          })}
        </div>
      </div>
    </div>
  );
}
