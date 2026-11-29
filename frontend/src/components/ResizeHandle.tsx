import { useState } from "react";

export function ResizeHandle({
  side,
  onDelta,
}: {
  side: "left" | "right";
  onDelta: (deltaPx: number) => void;
}) {
  const [hover, setHover] = useState(false);

  const handleMouseDown = (e: React.MouseEvent) => {
    e.preventDefault();
    let lastX = e.clientX;
    document.body.style.cursor = "col-resize";
    document.body.style.userSelect = "none";

    const onMove = (ev: MouseEvent) => {
      const dx = ev.clientX - lastX;
      lastX = ev.clientX;
      onDelta(side === "left" ? dx : -dx);
    };

    const onUp = () => {
      document.body.style.cursor = "";
      document.body.style.userSelect = "";
      window.removeEventListener("mousemove", onMove);
      window.removeEventListener("mouseup", onUp);
    };

    window.addEventListener("mousemove", onMove);
    window.addEventListener("mouseup", onUp);
  };

  return (
    <div
      onMouseDown={handleMouseDown}
      onMouseEnter={() => setHover(true)}
      onMouseLeave={() => setHover(false)}
      title="Drag to resize"
      style={{
        width: 5,
        flexShrink: 0,
        cursor: "col-resize",
        background: hover ? "#007acc" : "transparent",
        transition: "background 0.12s",
        zIndex: 5,
      }}
    />
  );
}
