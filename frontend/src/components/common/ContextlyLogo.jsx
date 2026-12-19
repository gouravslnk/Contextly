export function ContextlyLogo({ className = "h-8 w-8" }) {
  return (
    <svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 64 64" fill="none" className={className} aria-hidden="true">
      <defs>
        <linearGradient id="ctx-brand-grad" x1="6" y1="6" x2="58" y2="58" gradientUnits="userSpaceOnUse">
          <stop offset="0%" stopColor="#6366f1" />
          <stop offset="100%" stopColor="#8b5cf6" />
        </linearGradient>
      </defs>
      <rect x="4" y="4" width="56" height="56" rx="16" fill="url(#ctx-brand-grad)" />
      <path d="M42.5 22.5A14.5 14.5 0 1 0 42.5 41.5" stroke="#ffffff" strokeWidth="5.5" strokeLinecap="round" />
      <circle cx="43.5" cy="22" r="4" fill="#a5f3fc" />
      <circle cx="43.5" cy="42" r="4" fill="#fde68a" />
      <circle cx="24" cy="32" r="3.5" fill="#ffffff" />
      <path d="M27.5 30.5 40 23.5M27.5 33.5 40 40.5" stroke="#ffffff" strokeOpacity="0.7" strokeWidth="2.2" strokeLinecap="round" />
    </svg>
  );
}
