import { tr } from "../locale";

/* What we sell on a signal's play (backend: ri/offers.py, rules/offers.yaml): the offer, the first paid step, the asset and the style of the
   first message, on one line. Prices and scopes stay "to be set" until Delivery and Finance decide. A signal whose play names no offer says
   so rather than guess. */

type Named = { id: string; name: string; derived?: boolean; price?: string; scope?: string; what?: string; problem?: string; stage?: string } | null;
export type Offer = { play_id: string; play: string; offer: Named; entry_offer: Named; asset: Named; style: { id: string; name: string } | null;
  stage?: string; live?: boolean; set: boolean; offer_email?: boolean; core_play?: { id: string; name: string } } | null;

// Offer names are ours and stay in English; the rest is translated.
const name = (x: Named, translate: boolean) => (x ? (translate || x.derived ? tr(x.name) : x.name) : tr("not set"));

/** `o` undefined means the screen got no offer data (show nothing); null means the signal leads to no play. */
export function OfferLine({ o, className = "" }: { o: Offer | undefined; className?: string }) {
  if (o === undefined) return null;
  if (!o || !o.set) return <p className={`offer-line is-unset ${className}`}><span><b>{tr("Offer")}</b> {tr("not set")}</span></p>;
  const parts: [string, string, string | undefined][] = [
    [tr("Offer"), name(o.offer, false), o.offer?.price ? tr("Price {}", tr(o.offer.price)) : undefined],
    [tr("First step"), name(o.entry_offer, true), o.entry_offer?.what ? tr(o.entry_offer.what) : undefined],
    [tr("Asset"), name(o.asset, true), o.asset?.problem ? tr(o.asset.problem) : undefined],
    [tr("Style"), o.style ? tr(o.style.name) : tr("not set"), undefined]];
  return <p className={`offer-line ${className}`} aria-label={tr("What to offer, from the play {}", `${o.play_id} ${tr(o.play)}`)}>
    {parts.map(([k, v, hint]) => <span key={k} title={hint}><b>{k}</b> {v}</span>)}
    {o.offer_email && <span className="offer-line-warm" title={o.core_play ? tr("The offer of the play {}", tr(o.core_play.name)) : undefined}>
      {tr("They engaged with us, so an offer email is fine")}</span>}</p>;
}
