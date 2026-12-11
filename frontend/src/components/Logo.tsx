import { useId } from "react";

/** Gradient ids are made unique per instance: two logos on one page (sidebar + mobile bar) would otherwise
 *  share ids, and a copy inside a display:none container breaks the url(#id) reference for the other. */
export function Logo({ className }: { className?: string }) {
  const uid = useId().replace(/:/g, "");
  const lg = `vlg${uid}`, bg = `vbg${uid}`;
  return (
    <svg viewBox="0 0 512 512" className={className} aria-hidden>
      <defs>
        <linearGradient id={lg} x1="0" y1="0" x2="1" y2="1">
          <stop offset="0" stopColor="#ff5d6b" />
          <stop offset=".55" stopColor="#e0122a" />
          <stop offset="1" stopColor="#810f21" />
        </linearGradient>
        <radialGradient id={bg} cx=".5" cy=".35" r=".75">
          <stop offset="0" stopColor="#1d1d25" />
          <stop offset="1" stopColor="#050507" />
        </radialGradient>
      </defs>
      <rect width="512" height="512" rx="112" fill={`url(#${bg})`} />
      <rect x="6" y="6" width="500" height="500" rx="108" fill="none" stroke="#e0122a" strokeOpacity=".35" strokeWidth="6" />
      <path d="M120 132h76l60 170 60-170h76L292 392h-72z" fill={`url(#${lg})`} />
      <circle cx="256" cy="200" r="14" fill="#fff" fillOpacity=".92" />
    </svg>
  );
}
