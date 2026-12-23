// Icônes en trait simple, en attendant la DA.
const PATHS: Record<string, string> = {
  home: "M3 11l9-7 9 7v9a1 1 0 0 1-1 1h-5v-6H9v6H4a1 1 0 0 1-1-1z",
  agenda: "M4 6h16v14H4zM4 10h16M8 3v4M16 3v4",
  grid: "M4 4h7v7H4zM13 4h7v7h-7zM4 13h7v7H4zM13 13h7v7h-7z",
  plus: "M12 5v14M5 12h14",
  shield: "M12 3l8 3v6c0 5-3.5 8-8 9-4.500-1-8-4-8-9V6zM9 12l2 2 4-4",
  user: "M12 12a4 4 0 1 0 0-8 4 4 0 0 0 0 8zM4 21a8 8 0 0 1 16 0",
  kfet: "M5 8h11v6a5 5 0 0 1-5 5h-1a5 5 0 0 1-5-5zM16 10h2a2 2 0 0 1 0 4h-2M8 3v2M11 3v2",
  machines: "M5 3h14v18H5zM5 7h14M12 17a3.5 3.5 0 1 0 0-7 3.5 3.5 0 0 0 0 7z",
  plex: "M5 4h14v16H5zM10 9l5 3-5 3z",
  drive: "M3 15l4-9h10l4 9zM3 15v4h18v-4",
  wifi: "M2 9a15 15 0 0 1 20 0M5 12.5a10 10 0 0 1 14 0M8.5 16a5 5 0 0 1 7 0M12 19.5h.01",
  son: "M4 10v4h4l5 4V6L8 10zM16 9a4 4 0 0 1 0 6M18.5 6.5a8 8 0 0 1 0 11",
  link: "M10 14l4-4M9 7l1.5-1.5a4 4 0 0 1 5.6 5.6L15 12.5M15 17l-1.5 1.5a4 4 0 0 1-5.6-5.6L9 11.5",
  book: "M5 4h11a3 3 0 0 1 3 3v13H8a3 3 0 0 1-3-3zM5 17a3 3 0 0 1 3-3h11M9 8h6",
  phone: "M6 3h4l2 5-3 2a11 11 0 0 0 5 5l2-3 5 2v4a2 2 0 0 1-2 2A17 17 0 0 1 4 5a2 2 0 0 1 2-2z",
  cvis: "M5 8h14l-1 12H6zM9 8V6a3 3 0 0 1 6 0v2",
  card: "M3 6h18v12H3zM3 10h18M7 15h4",
  pin: "M9 4h6l-1 6 3 3H7l3-3zM12 13v7",
  bell: "M6 16V11a6 6 0 0 1 12 0v5l2 2H4zM10 20a2 2 0 0 0 4 0",
  photo: "M3 7h4l2-3h6l2 3h4v13H3zM12 17a4 4 0 1 0 0-8 4 4 0 0 0 0 8z",
  tree: "M12 21v-7M12 14l-4-4M12 14l4-4M8 10a3 3 0 1 1 0-.01M16 10a3 3 0 1 1 0-.01M12 9V6M12 6a2.5 2.5 0 1 1 0-.01",
  info: "M12 21a9 9 0 1 0 0-18 9 9 0 0 0 0 18zM12 11v6M12 7.5h.01",
  school: "M4 7h16v12H4zM9 7V5h6v2M4 12h16M10 12v2h4v-2",
  grade: "M12 3l2.7 5.7 6.3.8-4.6 4.3 1.2 6.2-5.6-3.1-5.6 3.1 1.2-6.2L3 9.5l6.3-.8z",
  average: "M4 20V11h4v9M10 20V5h4v15M16 20v-6h4v6M3 20h18",
  absence: "M4 6h16v14H4zM4 10h16M8 3v4M16 3v4M10 13l4 4M14 13l-4 4",
  printer: "M6 9V3h12v6M6 17H4v-6h16v6h-2M7 14h10v7H7z",
  folder: "M3 6a1 1 0 0 1 1-1h5l2 2h9a1 1 0 0 1 1 1v10a1 1 0 0 1-1 1H4a1 1 0 0 1-1-1z",
  file: "M6 3h8l5 5v13H6zM14 3v5h5",
  doc: "M6 3h8l5 5v13H6zM14 3v5h5M9 12h7M9 15h7M9 18h4",
  sheet: "M6 3h8l5 5v13H6zM14 3v5h5M9 12h7v6H9zM12.5 12v6M9 15h7",
  slides: "M6 3h8l5 5v13H6zM14 3v5h5M9 12h7v5H9z",
  download: "M12 4v11M7 10l5 5 5-5M5 20h14",
  upload: "M12 20V9M7 14l5-5 5 5M5 4h14",
  search: "M11 18a7 7 0 1 0 0-14 7 7 0 0 0 0 14zM16 16l4.5 4.5",
};

export default function Icon({ name, size = 22 }: { name: string; size?: number }) {
  return (
    <svg width={size} height={size} viewBox="0 0 24 24" fill="none" stroke="currentColor" strokeWidth="1.8"
      strokeLinecap="round" strokeLinejoin="round" aria-hidden="true">
      <path d={PATHS[name] ?? PATHS.link} />
    </svg>
  );
}
