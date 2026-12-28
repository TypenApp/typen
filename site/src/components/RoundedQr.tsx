"use client";

import React, { useMemo } from "react";
import QRCode from "qrcode";

const SIZE = 212;
const MARGIN = 2;

function inFinder(row: number, col: number, n: number): boolean {
  return (row < 7 && col < 7) || (row < 7 && col >= n - 7) || (row >= n - 7 && col < 7);
}

function Finder({ x, y, module }: { x: number; y: number; module: number }) {
  return (
    <g>
      <rect x={x} y={y} width={module * 7} height={module * 7} rx={module * 1.7} fill="#000000" />
      <rect
        x={x + module}
        y={y + module}
        width={module * 5}
        height={module * 5}
        rx={module * 1.15}
        fill="#ffffff"
      />
      <rect
        x={x + module * 2}
        y={y + module * 2}
        width={module * 3}
        height={module * 3}
        rx={module * 0.85}
        fill="#000000"
      />
    </g>
  );
}

/** The Typen mark, drawn in fixed colours so it stays readable on the white QR tile. */
function TypenMark({ x, y, width }: { x: number; y: number; width: number }) {
  return (
    <g transform={`translate(${x} ${y}) scale(${width / 88})`}>
      <rect width="88" height="64" rx="14" fill="#000000" />
      <text
        x="19.75"
        y="36"
        fontFamily="var(--font-sans), system-ui, sans-serif"
        fontWeight="700"
        fontSize="24"
        letterSpacing="-1"
        fill="#ffffff"
      >
        Aa
      </text>
      <rect x="54.25" y="33" width="13.75" height="3" rx="1" fill="#ffffff" />
      <path
        d="M20 46 q4 -5 8 0 t8 0 t8 0 t8 0 t8 0 t8 0"
        fill="none"
        stroke="#e5341a"
        strokeWidth="3.2"
        strokeLinecap="round"
      />
    </g>
  );
}

export function RoundedQr({ value, title }: { value: string; title: string }) {
  const qr = useMemo(() => QRCode.create(value, { errorCorrectionLevel: "H" }), [value]);
  const n = qr.modules.size;
  const module = SIZE / (n + MARGIN * 2);
  const markWidth = module * 8.2;
  const markHeight = (markWidth * 64) / 88;
  const pad = module * 0.7;
  const badgeW = markWidth + pad * 2;
  const badgeH = markHeight + pad * 2;
  const badgeX = (SIZE - badgeW) / 2;
  const badgeY = (SIZE - badgeH) / 2;

  const dots: React.ReactNode[] = [];
  for (let row = 0; row < n; row += 1) {
    for (let col = 0; col < n; col += 1) {
      if (!qr.modules.get(row, col) || inFinder(row, col, n)) continue;
      const x = (col + MARGIN) * module;
      const y = (row + MARGIN) * module;
      const cx = x + module / 2;
      const cy = y + module / 2;
      if (cx > badgeX && cx < badgeX + badgeW && cy > badgeY && cy < badgeY + badgeH) continue;
      dots.push(
        <rect
          key={`${row}-${col}`}
          x={x + module * 0.04}
          y={y + module * 0.04}
          width={module * 0.92}
          height={module * 0.92}
          rx={module * 0.28}
          fill="#000000"
        />,
      );
    }
  }

  return (
    <svg
      width={SIZE}
      height={SIZE}
      viewBox={`0 0 ${SIZE} ${SIZE}`}
      role="img"
      aria-label={title}
      className="block"
    >
      <rect width={SIZE} height={SIZE} fill="#ffffff" />
      {dots}
      <Finder x={MARGIN * module} y={MARGIN * module} module={module} />
      <Finder x={(MARGIN + n - 7) * module} y={MARGIN * module} module={module} />
      <Finder x={MARGIN * module} y={(MARGIN + n - 7) * module} module={module} />
      <rect x={badgeX} y={badgeY} width={badgeW} height={badgeH} rx={module * 1.1} fill="#ffffff" />
      <TypenMark x={badgeX + pad} y={badgeY + pad} width={markWidth} />
    </svg>
  );
}
