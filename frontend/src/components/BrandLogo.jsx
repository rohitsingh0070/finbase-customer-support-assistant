/**
 * Simple FinBase brand mark and wordmark component.
 */
function BrandLogo() {
  return (
    <div className="brand" aria-label="FinBase">
      <svg
        className="brand__icon"
        width="32"
        height="32"
        viewBox="0 0 32 32"
        fill="none"
        xmlns="http://www.w3.org/2000/svg"
        aria-hidden="true"
      >
        <rect width="32" height="32" rx="8" fill="#0F2A4A" />
        <path
          d="M9 10H23V13.5H13V15.5H20.5V19H13V23H9V10Z"
          fill="#FFFFFF"
        />
        <rect x="19" y="20" width="4" height="3" rx="1" fill="#2BB673" />
      </svg>
      <span className="brand__name">FinBase</span>
    </div>
  );
}

export default BrandLogo;
