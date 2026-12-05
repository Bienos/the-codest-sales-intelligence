/** The Sales OS wordmark: SALES in the heading face, OS knocked out of a pink square with the offset outline that The Codest's brand
    square and buttons carry. It sits beside The Codest's logo, never on it. The product's name is the same in every language.
    Colour follows the background: navy on light, white inside the navy sidebar (see .sos in design-system/components.css). */
export function SalesOsWordmark({ className }: { className?: string }) {
  return (
    <span className={className ? `sos ${className}` : "sos"} role="img" aria-label="Sales OS">
      <span className="sos-word" aria-hidden="true">Sales</span>
      <span className="sos-os" aria-hidden="true">OS</span>
    </span>
  );
}
