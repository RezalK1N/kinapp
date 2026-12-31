// Icônes en trait simple, tracées par le designer (24 × 24).
const PATHS: Record<string, string> = {
  home: "M3 11l9-8 9 8M5 10v11h14V10",
  agenda: "M4 5h16v16H4zM4 10h16M8 3v4M16 3v4",
  grid: "M4 4h7v7H4zM13 4h7v7h-7zM4 13h7v7H4zM13 13h7v7h-7z",
  plus: "M12 5v14M5 12h14",
  shield: "M12 3l8 3v6c0 5-3.5 8-8 9-4.500-1-8-4-8-9V6zM9 12l2 2 4-4",
  user: "M12 12a4 4 0 1 0 0-8 4 4 0 0 0 0 8zM4 21a8 8 0 0 1 16 0",
  kfet: "M5 9v12h10V9M15 11h2.5a2 2 0 0 1 2 2v3a2 2 0 0 1-2 2H15M8.5 12v6M11.5 12v6M5 9a2.5 2.5 0 0 1 1-4.8A3 3 0 0 1 11 3.5a2.7 2.7 0 0 1 4.3 1.7A2 2 0 0 1 15 9z",
  machines: "M5 3h14v18H5zM5 8h14M8 5.5h.01M8 14.5a4 4 0 1 0 8 0a4 4 0 1 0 -8 0",
  plex: "M3 4h18v16H3zM10 8.5l6 3.5-6 3.5z",
  drive: "M3 13l3-8h12l3 8v6H3zM3 13h18M7 16h.01",
  wifi: "M2 9a15 15 0 0 1 20 0M5.5 13a10 10 0 0 1 13 0M9 16.5a5 5 0 0 1 6 0M12 20h.01",
  son: "M4 10v4h4l5 4V6L8 10zM16 9a4 4 0 0 1 0 6M18.5 6.5a8 8 0 0 1 0 11",
  link: "M10 14a4 4 0 0 0 6 0l3-3a4 4 0 0 0-6-6l-1 1M14 10a4 4 0 0 0-6 0l-3 3a4 4 0 0 0 6 6l1-1",
  book: "M5 3h14v18H5zM9 3v18M12 8h4",
  phone: "M6 3h4l2 5-3 2a11 11 0 0 0 5 5l2-3 5 2v4a2 2 0 0 1-2 2A17 17 0 0 1 4 5a2 2 0 0 1 2-2z",
  cvis: "M2 3h3l2.5 12h11L21 7H5.8M9 7V4h2V2h2v2h0v3M14 7V3.5h4V7M8 10.5h12M12 7v8M16 7v8M7.5 20a1.5 1.5 0 1 0 3.0 0a1.5 1.5 0 1 0 -3.0 0M15.5 20a1.5 1.5 0 1 0 3.0 0a1.5 1.5 0 1 0 -3.0 0",
  card: "M3 6h18v12H3zM3 10h18M7 15h4",
  pin: "M8 3h8l-1.5 7 3 4h-11l3-4zM12 14v7",
  bell: "M6 16V11a6 6 0 0 1 12 0v5l2 2H4zM10 20a2 2 0 0 0 4 0",
  photo: "M3 7h4l2-3h6l2 3h4v13H3zM8 13a4 4 0 1 0 8 0a4 4 0 1 0 -8 0",
  tree: "M12 21v-7M12 14l-4-4M12 14l4-4M8 10a3 3 0 1 1 0-.01M16 10a3 3 0 1 1 0-.01M12 9V6M12 6a2.5 2.5 0 1 1 0-.01",
  info: "M3 12a9 9 0 1 0 18 0a9 9 0 1 0 -18 0M12 11v6M12 7h.01",
  school: "M4 10v4h3l9 5V5l-9 5zM7 14l1.5 6h3L10 15M19 9v6",
  average: "M4 20h16M7 20v-7M12 20V5M17 20v-10",
  absence: "M3 12a9 9 0 1 0 18 0a9 9 0 1 0 -18 0M6 6l12 12",
  printer: "M7 8V3h10v5M7 17H4V8h16v9h-3M7 14h10v7H7z",
  folder: "M3 6a1 1 0 0 1 1-1h5l2 2h9a1 1 0 0 1 1 1v10a1 1 0 0 1-1 1H4a1 1 0 0 1-1-1z",
  file: "M6 3h8l5 5v13H6zM14 3v5h5",
  doc: "M6 3h8l5 5v13H6zM14 3v5h5M9 12h7M9 15h7M9 18h4",
  sheet: "M6 3h8l5 5v13H6zM14 3v5h5M9 12h7v6H9zM12.5 12v6M9 15h7",
  slides: "M6 3h8l5 5v13H6zM14 3v5h5M9 12h7v5H9z",
  download: "M12 4v11M7 10l5 5 5-5M5 20h14",
  upload: "M12 20V9M7 14l5-5 5 5M5 4h14",
  synology: "M4 4h16v7H4zM4 13h16v7H4zM8 7.5h.01M8 16.5h.01",
  heart: "M12 20S3 14.5 3 8.8C3 6 5 4.5 7.3 4.5c2 0 3.7 1.2 4.7 3 1-1.8 2.7-3 4.7-3C19 4.5 21 6 21 8.8 21 14.5 12 20 12 20z",
  send: "M21 3L3 10l7 4 4 7zM10 14l11-11",
  boquette: "M14 4l6 6-3 3-6-6zM12.5 8.5L3 18l3 3 9.5-9.5",
  // Marteau, marmite et machine à coudre, serrés dans le même carré.
  maboquette: "M7 2l3 3-1.5 1.5-3-3zM6.2 4.2L1.5 9 3 10.500 7.700 5.800M13 5h8.500M13.500 5v3.500a2 2 0 0 0 2 2h3.500a2 2 0 0 0 2-2V5M16 2.800V1.500M18.500 2.800V1.500M5 21.500h14v-2H5zM16.500 19.500v-5.500a2 2 0 0 0-2-2h-6a2 2 0 0 0-2 2v1.500h3V14h3.500v5.500M8 15.500v2.500",
  vote: "M4 12h16v9H4zM8 12V3h8v9M10 7.5l1.5 1.5L14.5 6M8 16h8",
  poll: "M5 3h14v18H5zM8 8l1.5 1.5L12 7M8 15l1.5 1.5L12 14M14.5 8.5H17M14.5 15.5H17",
  search: "M11 18a7 7 0 1 0 0-14 7 7 0 0 0 0 14zM16 16l4.5 4.5",
};

export default function Icon({ name, size = 22 }: { name: string; size?: number }) {
  // Les notes : « /20 » en toutes lettres, plus parlant qu'un dessin.
  if (name === "grade") {
    return (
      <svg width={size} height={size} viewBox="0 0 24 24" fill="currentColor" aria-hidden="true">
        <text x="12" y="17" textAnchor="middle" fontSize="13" fontWeight="700" fontFamily="system-ui, sans-serif">/20</text>
      </svg>
    );
  }
  return (
    <svg width={size} height={size} viewBox="0 0 24 24" fill="none" stroke="currentColor" strokeWidth="1.8"
      strokeLinecap="round" strokeLinejoin="round" aria-hidden="true">
      <path d={PATHS[name] ?? PATHS.link} />
    </svg>
  );
}
