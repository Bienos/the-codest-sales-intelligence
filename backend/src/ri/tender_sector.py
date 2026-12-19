"""Who is buying: the buyer's sector for every open tender, so the list can show our ICP (banks first, then other financial services, then the
other ICP sectors) and keep public-sector notices out of the way.

Decided by rules first, in this order (the first that applies wins):
  1. named financial institutions and unmistakable patterns: central and development banks, financial supervisors and deposit guarantee
     schemes, exchanges and clearing houses, savings and cooperative banks (Sparkasse, Volksbank, Raiffeisen, sparebank...), named banks;
  2. public bodies that only look financial: social and statutory health insurance (Krankenkasse, ZUS, KRUS, NFZ, Försäkringskassan...),
     ministries of finance, tax and customs offices, finance departments of universities and cities;
  3. the linked account's segment on our own lists (Banking, Insurance, Payments...), when the notice is linked to a company;
  4. the word "bank" in any of our languages (blood, food, data and tissue banks excluded), insurers, pension funds, asset managers,
     payment and lending companies; with a public-sector word in the same name the rule is not sure;
  5. weaker hints (finance words, a fund, CPV 66 financial services, a company without a public or utility word in its name): not sure.
A notice the rules are not sure about is summarised, and the model's answer (summary "buyer_sector") decides its sector. A notice the rules
are sure is not ICP is never sent to the model. The rules are pure functions of the buyer name, the linked account and the CPV codes, and
RULES_VERSION is stored on each classified notice (sector_rules): raise it whenever a rule changes, and every open notice is reclassified on the
next read. A change to a notice or its account clears the version (triggers, migration 0099), so that notice is classified again.

The list's buyer chips (GROUPS, icp_view at the end) put The Codest's ICP in its own words: banks first, then insurers, payments and fintech,
lenders, pension funds and asset managers, and the institutions that run the financial markets (central banks, supervisors, exchanges);
then the other segments of the ICP map (ri.icp): enterprise software, digital commerce and specialist technology; every other buyer is
"other sectors", and "all" really is every open notice."""
from __future__ import annotations

import re
from dataclasses import dataclass
from datetime import UTC, datetime, timedelta
from typing import Any

PLANNED_DAYS = 365             # a prior information notice may come up to 12 months before the tender (rule SRC-07)
RULES_VERSION = 3              # 3 (1 Dec 2026): the other ICP segments (ri.icp) from the account's segment; software houses are not ICP
SECTORS = ("banking", "financial_services", "other_icp", "not_icp")
SECTOR_RANK = {"banking": 0, "financial_services": 1, "other_icp": 2, "not_icp": 3}
ICP = ("banking", "financial_services", "other_icp")
# What kind of buyer, within the sector (shown as a tag on the card).
KINDS = {
    "banking": ("bank", "central_bank", "development_bank", "savings_bank", "cooperative_bank", "building_society"),
    "financial_services": ("insurance", "payments", "market_infrastructure", "asset_management", "pension", "lending", "financial_software", "financial_authority"),
    "other_icp": ("digital_commerce", "enterprise_software", "adtech_martech", "specialist_tech"),
    "not_icp": ("public_body", "social_insurance", "public_finance", "company"),
}
# The fixed set the model chooses from (ri.tender_summary), and where each answer lands.
MODEL_SECTORS = {
    "bank": ("banking", "bank"), "central_bank": ("banking", "central_bank"), "development_bank": ("banking", "development_bank"),
    "insurance": ("financial_services", "insurance"), "payments": ("financial_services", "payments"),
    "capital_markets": ("financial_services", "market_infrastructure"), "asset_management": ("financial_services", "asset_management"),
    "pension_fund": ("financial_services", "pension"), "lending": ("financial_services", "lending"),
    "financial_software": ("financial_services", "financial_software"), "financial_authority": ("financial_services", "financial_authority"),
    "digital_commerce": ("other_icp", "digital_commerce"), "enterprise_software": ("other_icp", "enterprise_software"),
    "adtech_martech": ("other_icp", "adtech_martech"), "public_sector": ("not_icp", "public_body"), "other": ("not_icp", "company"),
}
PUBLIC_KINDS = {"central_bank", "development_bank", "financial_authority"}


@dataclass(frozen=True)
class Sector:
    sector: str              # banking, financial_services, other_icp, not_icp
    kind: str                # see KINDS
    public: bool = False     # owned or run by the state (central and development banks, supervisors, public pension and insurance bodies)
    sure: bool = True        # False: the model decides when it summarises the notice
    source: str = "rules"    # rules, account, model
    why: str = ""            # the words or field that decided it

    def as_row(self) -> dict[str, Any]:
        return {"buyer_sector": self.sector, "buyer_kind": self.kind, "buyer_public": self.public, "sector_sure": self.sure,
                "sector_source": self.source, "sector_why": self.why[:120]}


def _rx(*parts: str) -> re.Pattern[str]:
    return re.compile("|".join(parts), re.I)


B = r"(?<!\w)"          # word start
E = r"(?![\w])"         # word end

# ---- 1. unmistakable financial institutions
CENTRAL_BANK = _rx(
    rf"{B}(central bank|zentralbank\w*|bundesbank|\w*nationalbank\w*|national bank of|narodowy bank polski|narodna banka|národná banka|národní banka|nemzeti bank|"
    r"banca na[tț]ional[aă]|banca d'italia|banco de españa|banco de portugal|banque de france|banque centrale|banque nationale|de nederlandsche bank|nationale bank|"
    r"bank of (england|greece|lithuania|latvia|finland|slovenia|estonia|albania)|riksbank\w*|norges bank|suomen pankki|eesti pank|latvijas banka|lietuvos bankas|"
    rf"banka slovenije|seðlabanki|bank for international settlements|българска народна банка|τράπεζα της ελλάδος|ceska narodni banka){E}")
DEVELOPMENT_BANK = _rx(
    rf"{B}(kfw|kreditanstalt für wiederaufbau|\w*förderbank|\w*foerderbank|\w*investitionsbank|nrw\.?bank|l-bank|\w*rentenbank|bank gospodarstwa krajowego|bgk|"
    r"european investment (bank|fund)|eib|ebrd|european bank for reconstruction|nordic investment bank|\w*development bank|entwicklungsbank|razvojna banka|"
    r"rozvojov\w* bank\w*|husbanken|"
    r"british business bank|national wealth fund|uk infrastructure bank|scottish national investment bank|caisse des d[ée]p[ôo]ts|bpifrance|cassa depositi|"
    r"instituto de cr[ée]dito oficial|finnvera|v[æa]kstfonden|polski fundusz rozwoju|austria wirtschaftsservice|kontrollbank|uk export finance|"
    rf"export credit\w*|exportkredit\w*|eksportkreditt\w*|eksfin|kuke|eifo|investeringsfonden for udviklingslande|swedfund|norfund|almi företagspartner){E}")
AUTHORITY = _rx(
    rf"{B}(bafin|bundesanstalt für finanzdienstleistungsaufsicht|finanzmarktaufsicht|fma|finma|financial conduct authority|fca|prudential regulation authority|"
    r"komisj\w* nadzoru finansowego|knf|finansinspektionen|finanstilsynet|finanssivalvonta|fjármálaeftirlit\w*|the pensions regulator|payment systems regulator|"
    r"financial ombudsman\w*|rzecznik\w* finansow\w*|financial services compensation scheme|fscs|bankowy fundusz gwarancyjny|bfg|bankenes sikringsfond|"
    r"einlagensicherung\w*|\w*sicherungsfonds?|deposit (guarantee|protection)\w*|garantiformuen|finansiel stabilitet|single resolution board|european banking authority|"
    r"eiopa|esma|european securities and markets|finanzagentur|debt management (office|agency)|national treasury management|riksgälden\w*|"
    rf"money and pensions service|financial supervis\w*|finanzaufsicht|dg fisma|resolution (authority|fund)|financial stability board){E}")
MARKET_INFRA = _rx(
    rf"{B}(\w*b[öo]rse|boerse\w*|stock exchange|securities exchange|gie[łl]d\w* papier\w*|towarowa gie[łl]da\w*|krajowy depozyt\w*|kdpw|krajowa izba rozliczeniowa|"
    r"clearstream|euroclear|euronext|nasdaq|lch|clearing house|central counterparty|central securities depository|verdipapirsentral\w*|vp securities|"
    rf"bankgirot|bankgirocentralen|pay\.uk|swift|six group|oslo b[øo]rs|nord pool|european energy exchange|london metal exchange|lseg){E}")
SAVINGS_BANK = _rx(rf"{B}(\w*sparkass\w*|sparebank\w*|sparbank\w*|sparekass\w*|caisse d'[ée]pargne|cassa di risparmio|caja de ahorros|s[äa]ästöpankki|savings bank){E}")
COOP_BANK = _rx(rf"{B}(\w*volksbank\w*|raiffeisen\w*|genossenschaftsbank|dz bank|bank\w* spółdzielcz\w*|spółdzielcz\w* bank\w*|osuuspankki|andelskasse\w*|"
                rf"cooperative bank|co-operative bank|credit union|spółdzielcza kasa oszczędnościowo\w*|skok){E}")
BUILDING_SOCIETY = _rx(rf"{B}(building society|\w*bausparkasse){E}")
NAMED_BANK = _rx(
    rf"{B}(girozentrale|pko bank polski|pko bp|bank pekao|pekao|mbank|santander bank|ing bank|alior bank|bnp paribas bank|bank millennium|credit agricole bank|bank ochrony środowiska|"
    r"handelsbanken|nordea|danske bank|dnb bank|swedbank|seb|landesbank\w*|helaba|bayernlb|nord/lb|lbbw|dekabank|deka|aareal|commerzbank|deutsche bank|"
    r"hypovereinsbank|unicredit|erste (bank|group)|bawag|bank austria|\w*kantonalbank|postbank|postfinance|ubs|credit suisse|julius b[äa]r|vontobel|"
    r"lloyds banking|barclays|hsbc|natwest|tsb bank|metro bank|starling bank|monzo|revolut|national savings and investments|ns&i|"
    rf"op financial|op ryhmä|aktia|jyske bank|nykredit|sydbank|arion|íslandsbanki|landsbankinn){E}")
NAMED_INSURER = _rx(
    rf"{B}(powszechny zakład ubezpieczeń|pzu|warta|ergo hestia|allianz (se|ag|versicherung\w*|lebensversicherung\w*|insurance|partners|trade|suisse|polska|deutschland)|allianz-\w*versicherung\w*|assicurazioni generali|generali (versicherung\w*|deutschland|polska|insurance|österreich)|axa|zurich insurance|aviva|legal & general|munich re|swiss re|hannover r(e|ück)|"
    r"talanx|uniqa|vienna insurance|wiener städtische|helvetia|baloise|die mobiliar|signal iduna|huk-coburg|debeka|provinzial|tryg|gjensidige|storebrand|"
    rf"sampo|lähitapiola|fennia|folksam|länsförsäkringar|skandia|topdanmark|alm\. brand|phoenix group|lloyd's|admiral group|direct line){E}")
NAMED_PENSION = _rx(
    rf"{B}(nest corporation|national employment savings trust|railpen|universities superannuation|pension protection fund|local pensions partnership|"
    rf"lgps central|brunel pension|london civ|keva|varma|ilmarinen|elo mutual|pfa pension|pensam|sampension|atp|kommunal landspensjonskasse|klp){E}")
FIN_SOFTWARE = _rx(rf"{B}(finanz informatik|atruvia|fiducia|core banking|banking software|fintech\w*){E}")

# ---- 2. public bodies that only look financial
SOCIAL_INSURANCE = _rx(
    rf"{B}(\w*krankenkasse\w*|ersatzkasse\w*|bkk|aok|knappschaft\w*|\w*rentenversicherung\w*|\w*unfallversicherung\w*|unfallkasse\w*|berufsgenossenschaft\w*|"
    r"\w*sozialversicherung\w*|\w*pensionsversicherung\w*|gesundheitskasse|gesetzliche\w* kranken\w*|gkv\w*|försäkringskassan|pensionsmyndigheten|"
    r"statens tjänstepensionsverk|zakład ubezpieczeń społecznych|zus|kas\w* rolniczego ubezpieczenia|krus|narodow\w* fundusz\w* zdrowia|nfz|"
    r"arbeids- og velferds\w*|nav|kela|kansaneläkelaitos|udbetaling danmark|social security|national insurance|work and pensions|dwp|"
    r"assurance maladie|allocations familiales|caisse nationale|suva|ausgleichskasse\w*|familienkasse|arbeitslosen\w*|sociale verzekering\w*|"
    rf"uwv|ubezpiecze\w* społeczn\w*|social insurance|health insurance fund|nhs pensions){E}")
PUBLIC_FINANCE = _rx(
    rf"{B}((ministry|ministerium|ministerstw\w*|ministère|ministerio|ministarstvo|ministrstvo|ministerie|ministerstvo|departement\w*|department)\W+(\w+\W+){{0,3}}"
    r"(financ\w*|finanz\w*|finans\w*|funduszy)|\w*finanzministerium|finansų ministerij\w*|finansdepartement\w*|hm treasury|treasury department|"
    r"\w*finanzamt\w*|\w*finanzverwaltung|\w*finanzdirektion|landesamt für finanzen|bundesamt für finanzen|zentrale beschaffungsstelle der bundesfinanzverwaltung|"
    r"\w*finanzbehörde|senatsverwaltung für finanzen|inspection générale des finances|centrum informatyki resortu finansów|krajow\w* administracj\w* skarbow\w*|"
    r"izb\w* administracji skarbowej|\w*skarbow\w*|tax|taxes|hmrc|revenue|skatteverket|skatteetaten|skattestyrelsen|verohallinto|valstybinė mokesčių|"
    rf"customs|\w*zoll\w*|tullverket|muitin\w*|kammarkollegiet|ekonomistyrningsverket|dezernat finanzen|finanzabteilung|rechenzentrum der finanzverwaltung|"
    rf"rural payments|paying agency|agencja restrukturyzacji\w*|zahlstelle){E}")
NOT_A_FINANCE_BANK = _rx(
    rf"{B}((blood|food|tissue|milk|data|seed|gene|sperm|skin|eye|bone|image|time|land|bio|cord)\s?-?bank\w*|bank\w* (krwi|tkanek|żywności|mleka|komórek|danych)|"
    r"\w*datenbank\w*|\w*blutbank\w*|\w*bildbank\w*|\w*samenbank\w*|\w*genbank\w*|\w*biobank\w*|bankside|banksia|bank holiday|bankstown|fairbanks|"
    rf"south ?bank|north ?bank|west ?bank|banks? (road|street|lane)){E}")
QUALITY_ASSURANCE = _rx(rf"{B}(quality assurance|qualitätssicherung){E}")

# ---- 4. the generic words
BANK = _rx(rf"{B}(bank\w*|\w+bank(en|s)?|banca|banche|banque\w*|banco|banka|bankas|pank|pankki|τράπεζα|банка){E}")
INSURANCE = _rx(
    rf"{B}(\w*versicherung\w*|\w*versicherer\w*|\w*versicherungs\w*|insurance|insurer\w*|reinsur\w*|assurance\w*|assureur\w*|assicura\w*|aseguradora\w*|seguros|"
    rf"\w*ubezpiecze\w*|\w*f[öo]rs[äa]kring\w*|\w*forsikring\w*|\w*vakuutus\w*|verzekering\w*|lloyd's|mutuelle\w*|pzu|warta|ergo hestia){E}")
PENSION = _rx(
    rf"{B}(pension\w*|pensjon\w*|pensions?kass\w*|pensionsfonds|pensioenfonds|\w*versorgungswerk\w*|\w*versorgungskasse\w*|versorgungskammer|zusatzversorgung\w*|"
    r"versorgungsanstalt\w*|personalvorsorge|vorsorgestiftung|vorsorgeeinrichtung|superannuation|\w*eläke\w*|tillægspension|ap-fonden|ap7|"
    rf"fundusz\w* emerytaln\w*|powszechne towarzystwo emerytalne|pte|alecta|amf pension|caisse de retraite|caisse de prévoyance\w*|retraite\w*){E}")
# pensioners' homes and clubs are not pension funds
NOT_A_PENSION = _rx(rf"{B}(pensionist\w*|pensionär\w*|pensionat\w*|\w*wohnh[äa]user|seniorenheim\w*){E}")
PENSION_PROVIDER = _rx(rf"{B}(fund|funds|scheme|partnership|plan|trust|pool|foundation|\w*(fonds?|fonden|kasse|kassa|werk|kammer|anstalt|stiftung)|tillægspension|eläkeyhtiö|työeläke\w*){E}")
PAYMENTS = _rx(rf"{B}(payments?|zahlungsverkehr|zahlungsdienst\w*|p[łl]atno[śs]c\w*|e-money|card acquir\w*|visa europe|mastercard|klarna|adyen|worldline|nexi|nets|vipps|mobilepay|swish){E}")
LENDING = _rx(rf"{B}(leasing|factoring|kredit\w*|credit\w*|crédit|kredyt\w*|lending|lender\w*|loans?|hypothek\w*|mortgage\w*){E}")
ASSET_MGMT = _rx(
    rf"{B}(asset management|investment management|fund management|kapitalverwaltung\w*|kapitalanlage\w*|fondsgesellschaft|fondsmægler\w*|kapitalforvaltning|"
    rf"towarzystw\w* funduszy inwestycyjnych|tfi|wealth management|verm[öo]gensverwaltung\w*|private equity|folketrygdfondet|nbim){E}")
OTHER_ICP = _rx(rf"{B}(e-?commerce|online shop|webshop|marketplace|onlinehandel|handel internetowy|sklep internetowy|adtech|martech|advertising technology){E}")

# ---- 5. weaker hints
WEAK_FINANCE = _rx(rf"{B}(financ\w*|\w*finanz\w*|finans\w*|treasury|capital|invest\w*|fund|funds|fonds|fundusz\w*|rahasto\w*|kasse|kassa|kasa|caisse|exchange|clearing|securities|wertpapier\w*|bourse){E}")
COMPANY = _rx(rf"{B}(ag|gmbh|kg|kgaa|se|sa|s\.a\.|spa|s\.p\.a\.|srl|s\.l\.|nv|n\.v\.|bv|b\.v\.|ab|asa|as|a/s|aps|oy|oyj|plc|ltd|limited|llc|inc|"
                 rf"s\.r\.o\.|a\.s\.|d\.o\.o\.|d\.d\.|zrt\.?|sp\. z o\.o\.|spółka akcyjna|spółka z ograniczoną odpowiedzialnością|aktiengesellschaft){E}")
# Public-sector words (ministries, cities, agencies, hospitals, schools, police...) in the languages of our markets and the countries TED covers.
PUBLIC = _rx(
    rf"{B}(ministry|ministerium|\w*ministerium|ministerie|ministerstw\w*|minist[èe]re|ministerio|ministarstvo|ministrstvo|ministerstvo|ministeri\w*|departement\w*|"
    r"department (of|for)|home office|cabinet office|\w*council|municipal\w*|borough|city of|county|gemeinde\w*|\w*stadt|stadt\w*|landkreis|landratsamt|bezirk\w*|"
    r"kommun\w*|kommune|region\w*|landsting|gmina|powiat\w*|starostwo|miasto|miasta|województw\w*|urząd\w*|urzad\w*|nhs|hospital\w*|\w*krankenhaus\w*|\w*klinik\w*|"
    r"savivaldyb\w*|pašvaldīb\w*|omavalitsus|občina|obec|město|commune\w*|mairie|ville de|comune|ayuntamiento|câmara municipal|"
    r"sjukhus\w*|sykehus\w*|szpital\w*|universit\w*|uniwersytet\w*|politechnik\w*|hochschule\w*|college|school\w*|schule\w*|szkoł\w*|akademi\w*|academy|"
    r"police|polizei\w*|polis\w*|policj\w*|fire (and rescue )?service|feuerwehr|bundesamt|landesamt|\w*amt|amt\w*|agency|agentur\w*|agencj\w*|aģentūra|agentūra|"
    r"\w*myndighet\w*|\w*verket|\w*etaten|\w*direktoratet|\w*styrelsen|\w*tilsynet|virasto|keskus|government|regierung|regering\w*|rząd\w*|parliament|bundestag|landtag|"
    r"embassy|armed forces|bundeswehr|defen[cs]e|army|navy|court|gericht\w*|sąd\w*|prokuratur\w*|staatsanwalt\w*|institut\w*|instytut\w*|museum|muzeum|library|biblioteka|"
    r"państwow\w*|krajow\w*|narodow\w*|staatlich\w*|statens|state|states|riigi|valstybės|federal|bundes\w*|freistaat|land berlin|kanton|canton\w*|république|republic|"
    r"aör|anstalt des öffentlichen rechts|körperschaft des öffentlichen rechts|zweckverband|stiftung|foundation|stichting|fundacja|fundació|fundación|"
    r"european (commission|parliament|union)|eu-lisa|\w*komission|commission|authority|behörde|\w*behörde|zakład\w*|inspektorat\w*|służb\w*|straż\w*|"
    r"\w*werke|stadtwerke\w*|energie\w*|energy|energi\w*|strom|power|elektr\w*|electric\w*|wasser\w*|water|vatten\w*|vann\w*|wodociąg\w*|gas|gaz\w*|netz\w*|grid|"
    r"bahn\w*|rail\w*|kolej\w*|pkp|transport\w*|transmission|verkehr\w*|traffic|\w*traffic|liikenne\w*|metro|tram\w*|airport|flughafen|lotnisk\w*|lennujaam|avinor|port of|"
    r"hafen\w*|hamn\w*|havn\w*|poczta|post|infra\w*|\w*infrastru\w*|abfall\w*|\w*avfall\w*|waste|odpad\w*|ceste|\w*avtocest\w*|autostrad\w*|kelių|\w*grid|"
    r"rundfunk|radio|televisi\w*|televizi\w*|broadcast\w*|nemocnic\w*|medyczn\w*|medical|\w*klinik\w*|laborator\w*|forschung\w*|research|helmholtz\w*|"
    r"wohnungs\w*|bostad\w*|\w*bostäder|housing|catering|consip|enedis|edf|enel|enexis|e\.on|eon|rwe|uniper|"
    r"theat\w*|orchest\w*|gesundheit\w*|health\w*|zdrow\w*|komunaln\w*|komunikacyjn\w*|mieszkaniow\w*|\w*netze?|plyn\w*|plinovod\w*|kommunal\w*|"
    r"ammattikorkeakoulu|\w*yrkeshögskola|\w*högskola|hogeschool|sairaala\w*|terveys\w*|plovidb\w*|šume|lasy|forst\w*|"
    rf"orlen|tauron|energa|enea|pge|vattenfall|fortum|ørsted|statkraft|equinor|asfinag|autobahn\w*|highways|motorway\w*){E}")
# fund-like names that are public bodies whatever else they say
PUBLIC_FUND = _rx(rf"{B}(fundusz\w* (ochrony|rehabilitacji|zdrowia|pracy|rozwoju regionalnego|polityki)|ministerstwo funduszy|noodfonds\w*|innovationsfonden|forskningsfond\w*|"
                  rf"lotteri\w*|lottery|kulturfond\w*|regionalfonds){E}")
CPV_FINANCE = re.compile(r"^66")
SEGMENT_SECTOR = [
    (re.compile(r"\b(bank\w*|banca|banque|building societ\w*|sparkass\w*|credit union)\b", re.I), ("banking", "bank")),
    (re.compile(r"insur\w*|reinsur\w*|versicher\w*", re.I), ("financial_services", "insurance")),
    (re.compile(r"payment\w*", re.I), ("financial_services", "payments")),
    (re.compile(r"capital market\w*|exchange\w*|clearing|securities|brokerage", re.I), ("financial_services", "market_infrastructure")),
    (re.compile(r"asset management|wealth|investment|fund\b|private equity", re.I), ("financial_services", "asset_management")),
    (re.compile(r"pension\w*", re.I), ("financial_services", "pension")),
    (re.compile(r"lending|lender\w*|leasing|mortgage\w*|credit\b|factoring", re.I), ("financial_services", "lending")),
    (re.compile(r"financial software|fintech|regtech|financial data|insurtech|wealthtech", re.I), ("financial_services", "financial_software")),
    (re.compile(r"financial services|finance|financial", re.I), ("financial_services", "lending")),
]
# the other ICP segments (ri.icp), as a kind of buyer within "other_icp"
_OTHER_ICP_KIND = {"commerce": "digital_commerce", "software": "enterprise_software", "specialist": "specialist_tech"}


def _hit(rx: re.Pattern[str], text: str) -> str:
    m = rx.search(text)
    return m.group(0).strip() if m else ""


def _segment(*values: str | None) -> tuple[str, str] | None:
    """The account's segment by the ICP map (ri.icp): a financial segment keeps its finer kind (bank, insurance, payments...), the other ICP
    segments land in "other_icp", and sellers (software houses, consultancies) or sectors outside the map decide nothing here."""
    from .icp import classify_segment
    for v in values:
        if not v or not v.strip():
            continue
        hit = classify_segment(v)
        if not hit or hit[0] == "other":
            continue
        segment, sector = hit
        if segment in _OTHER_ICP_KIND:
            return ("other_icp", "adtech_martech" if sector == "adtech_martech" else _OTHER_ICP_KIND[segment])
        if sector == "financial_software":
            return ("financial_services", "financial_software")
        for rx, out in SEGMENT_SECTOR:
            if rx.search(v):
                return out
        if segment == "banks" or sector == "banking":
            return ("banking", "bank")
        return ("financial_services", {"payments": "payments", "merchant_payments": "payments", "embedded_finance": "payments", "insurance": "insurance",
                                       "asset_management": "asset_management", "wealthtech": "asset_management", "fintech": "financial_software"}.get(sector, "lending"))
    return None


def classify(name: str | None, *, segment: str | None = None, list_segment: str | None = None, list_eligibility: str | None = None,
             entity_type: str | None = None, cpv: list[str] | tuple[str, ...] | None = None, model_sector: str | None = None) -> Sector:
    """The buyer's sector by the rules above. `segment`, `list_segment`, `list_eligibility` and `entity_type` come from the linked account,
    `model_sector` from the summary (one of MODEL_SECTORS), used only where the rules are not sure."""
    n = re.sub(r"\s+", " ", name or "").strip()
    rule = _rules(n, segment=segment, list_segment=list_segment, list_eligibility=list_eligibility, entity_type=entity_type, cpv=cpv)
    if rule.sure or model_sector not in MODEL_SECTORS:
        return rule
    sector, kind = MODEL_SECTORS[model_sector]
    public = kind in PUBLIC_KINDS or (rule.public and sector == rule.sector)
    return Sector(sector, kind, public, True, "model", f"model: {model_sector}")


def _rules(n: str, *, segment: str | None, list_segment: str | None, list_eligibility: str | None, entity_type: str | None,
           cpv: list[str] | tuple[str, ...] | None) -> Sector:
    public_word = _hit(PUBLIC, n) or ("public body" if entity_type == "public_body" else "")
    # 1. unmistakable
    for rx, sector, kind, public in ((CENTRAL_BANK, "banking", "central_bank", True), (DEVELOPMENT_BANK, "banking", "development_bank", True),
                                     (AUTHORITY, "financial_services", "financial_authority", True),
                                     (MARKET_INFRA, "financial_services", "market_infrastructure", False)):
        if w := _hit(rx, n):
            return Sector(sector, kind, public, True, "rules", w)
    social = _hit(SOCIAL_INSURANCE, n)
    if not social:
        for rx, kind in ((NAMED_BANK, "bank"), (SAVINGS_BANK, "savings_bank"), (COOP_BANK, "cooperative_bank"), (BUILDING_SOCIETY, "building_society")):
            if w := _hit(rx, n):
                return Sector("banking", kind, False, True, "rules", w)
        for rx, kind in ((NAMED_INSURER, "insurance"), (NAMED_PENSION, "pension"), (FIN_SOFTWARE, "financial_software")):
            if w := _hit(rx, n):
                return Sector("financial_services", kind, False, True, "rules", w)
    # 2. public bodies that only look financial
    if social:
        return Sector("not_icp", "social_insurance", True, True, "rules", social)
    if w := _hit(PUBLIC_FINANCE, n) or _hit(PUBLIC_FUND, n):
        return Sector("not_icp", "public_finance", True, True, "rules", w)
    # 3. the linked account on our lists
    seg = _segment(list_segment if list_segment and not re.fullmatch(r"(?i)enterprise|scale-?up|large bank|review", list_segment.strip()) else None, segment)
    if seg and entity_type != "public_body" and (list_eligibility or "").lower() != "out of scope":
        return Sector(seg[0], seg[1], False, True, "account", f"account segment: {segment or list_segment}")
    # 4. the generic words; a public-sector word next to them leaves the decision to the model
    unsure_public = bool(public_word)
    if (w := _hit(BANK, n)) and not _hit(NOT_A_FINANCE_BANK, n):
        return Sector("banking", "bank", unsure_public, not unsure_public, "rules", w)
    if (w := _hit(INSURANCE, n)) and not _hit(QUALITY_ASSURANCE, n):
        return Sector("financial_services", "insurance", unsure_public, not unsure_public, "rules", w)
    if (w := _hit(PENSION, n)) and not _hit(NOT_A_PENSION, n):
        sure = bool(_hit(PENSION_PROVIDER, n)) or not unsure_public
        return Sector("financial_services", "pension", unsure_public, sure, "rules", w)
    for rx, kind in ((ASSET_MGMT, "asset_management"), (PAYMENTS, "payments"), (LENDING, "lending")):
        if w := _hit(rx, n):
            return Sector("financial_services", kind, unsure_public, not unsure_public, "rules", w)
    if w := _hit(OTHER_ICP, n):
        return Sector("other_icp", "adtech_martech" if re.search(r"adtech|martech|advertising", w, re.I) else "digital_commerce", False, False, "rules", w)
    # 5. weaker hints: the model decides unless the name is plainly a public body
    if public_word:
        return Sector("not_icp", "public_body", True, True, "rules", public_word)
    if w := _hit(WEAK_FINANCE, n):
        return Sector("not_icp", "company", False, False, "rules", f"finance word: {w}")
    if any(CPV_FINANCE.match(str(c or "")) for c in (cpv or ())):
        return Sector("not_icp", "company", False, False, "rules", "CPV 66 financial services")
    if w := _hit(COMPANY, n):
        return Sector("not_icp", "company", False, False, "rules", f"company: {w}")
    return Sector("not_icp", "public_body", False, True, "rules", "no financial or company sign in the name")


# ------------------------------------------------------------------------------------------------ stored on the notice
# What the stored classification was made from: a changed name, linked account, CPV codes, model answer or rule version makes it due again.
BASIS_SQL = ("md5(concat_ws('|', %s::text, n.buyer_name, n.buyer_org_id::text, o.segment, o.list_icp_segment, o.list_eligibility, o.entity_type, "
             "array_to_string(n.service_codes, ','), n.summary->>'buyer_sector'))")


def classify_open(conn: Any, *, limit: int = 5000) -> int:
    """Classify every open notice not yet classified under the current rules (normally none: one indexed look-up). Returns how many changed.

    A notice carries the rules version it was classified under (sector_rules); triggers clear it when anything the sector is made from changes
    (migration 0099). Every open notice is classified, software work or not: before, the others stayed due and were checked on every call.
    So are the planned tenders of the last PLANNED_DAYS days (prior information notices, market consultations: status 'planning'), so the
    Tenders page can show which buyers of our ICP are preparing one (ri.tenders.planned)."""
    from .db import qa
    rows = qa(conn, f"""
        SELECT n.id, n.buyer_name, n.service_codes, n.summary->>'buyer_sector' AS model_sector,
               o.segment, o.list_icp_segment, o.list_eligibility, o.entity_type, {BASIS_SQL} AS basis
        FROM procurement_notices n LEFT JOIN organizations o ON o.id = n.buyer_org_id
        WHERE (n.sector_rules IS NULL OR n.sector_rules < %s OR n.sector_rules > %s)
          AND ((n.status IN ('open', 'amended') AND n.deadline_at > now())
               OR (n.status = 'planning' AND coalesce(n.published_at, n.first_seen_at) > now() - make_interval(days => %s)))
        LIMIT %s""", [RULES_VERSION, RULES_VERSION, RULES_VERSION, PLANNED_DAYS, limit])      # noqa: S608
    for r in rows:
        s = classify(r["buyer_name"], segment=r["segment"], list_segment=r["list_icp_segment"], list_eligibility=r["list_eligibility"],
                     entity_type=r["entity_type"], cpv=r["service_codes"], model_sector=r["model_sector"])
        row = s.as_row()
        conn.execute("UPDATE procurement_notices SET buyer_sector=%(buyer_sector)s, buyer_kind=%(buyer_kind)s, buyer_public=%(buyer_public)s, "
                     "sector_sure=%(sector_sure)s, sector_source=%(sector_source)s, sector_why=%(sector_why)s, sector_basis=%(basis)s, "
                     "sector_rules=%(rules)s WHERE id=%(id)s", {**row, "basis": r["basis"], "rules": RULES_VERSION, "id": r["id"]})
    return len(rows)


# ------------------------------------------------------------------------------------------------ the list's buyer chips
# The Codest's ICP for tenders, in the order the list shows it. "icp" is the five financial groups and the other ICP segments of the ICP map
# (ri.icp: digital commerce, enterprise software, specialist technology); "other" is everyone else (public bodies, utilities, companies
# outside the map...); "all" is every open notice.
GROUPS = ("banks", "insurers", "payments", "lending", "markets", "software", "commerce", "specialist", "other")
FINANCE_GROUPS = GROUPS[:5]
OTHER_ICP_GROUPS = ("software", "commerce", "specialist")
ICP_GROUPS = (*FINANCE_GROUPS, *OTHER_ICP_GROUPS)
_OTHER_ICP_GROUP = {"enterprise_software": "software", "digital_commerce": "commerce", "adtech_martech": "specialist", "specialist_tech": "specialist"}
GROUP_KINDS: dict[str, tuple[str, ...]] = {
    "banks": ("bank", "savings_bank", "cooperative_bank", "building_society", "development_bank"),
    "insurers": ("insurance",),
    "payments": ("payments", "financial_software"),
    "lending": ("lending", "asset_management", "pension"),
    "markets": ("market_infrastructure", "central_bank", "financial_authority"),
}
_GROUP_OF_KIND = {k: g for g, kinds in GROUP_KINDS.items() for k in kinds}
GROUP_RANK = {g: i for i, g in enumerate(GROUPS)}
VIEWS = ("icp", "all", *GROUPS)
VALUE_STEPS = {"100k": 100_000, "500k": 500_000, "1m": 1_000_000}
WITHIN_STEPS = (7, 14, 30, 60)
NEW_DAYS = 7                                   # "new": published in the last week
CPV_TOKEN = re.compile(r"^\d{4,8}(-\d)?$")     # a CPV code (or its first digits) typed into the search


def group_of(sector: str | None, kind: str | None) -> str:
    """Which buyer chip a notice (or a company) belongs to."""
    if sector == "other_icp":
        return _OTHER_ICP_GROUP.get(kind or "", "other")
    if sector not in ("banking", "financial_services"):
        return "other"
    return _GROUP_OF_KIND.get(kind or "", "banks" if sector == "banking" else "lending")


def cpv_prefix(token: str) -> str:
    """A typed CPV code as a prefix: "72262000" is 72262 and everything under it, "72000000" the whole division 72."""
    code = token.split("-")[0]
    if len(code) == 8:
        short = code.rstrip("0")
        return short if len(short) >= 2 else code[:2]
    return code


def split_search(q: str) -> tuple[str, list[str]]:
    """The words of a search, and the CPV codes in it (as prefixes)."""
    parts = (q or "").split()
    return " ".join(t for t in parts if not CPV_TOKEN.match(t)), [cpv_prefix(t) for t in parts if CPV_TOKEN.match(t)]


def arrange(items: list[dict[str, Any]], *, view: str = "icp", region: str = "core", country: str = "", min_days: int = 3, max_days: int = 0,
            min_value: float = 0, fit: str = "", work_type: str = "", status: str = "", sort: str = "fit",
            now: datetime | None = None) -> tuple[list[dict[str, Any]], dict[str, Any], dict[str, Any]]:
    """Filter the open notices (from ri.tenders.open_tenders, every region and sector) by the chips and filters, and count what each
    choice would show: every count leaves out its own filter and applies all the others (choosing a region also clears the country).
    Returns the shown notices (ICP groups in order, banks first; `sort` within each group, then soonest deadline), the counts and the facets."""
    from .tenders import CORE_REGIONS, FIT_RANK, fit_level, has_summary, in_region, work_kind
    now = now or datetime.now(UTC)
    shown_groups = set(ICP_GROUPS) if view == "icp" else set(GROUPS) if view == "all" else {view}
    allowed_fit = {"strong": {"strong"}, "possible": {"strong", "possible"}}.get(fit)
    fresh = now - timedelta(days=NEW_DAYS)
    groups = {g: 0 for g in GROUPS}
    by_sector = {k: 0 for k in SECTOR_RANK}
    regions: dict[str, int] = {}
    countries: dict[str, int] = {}
    values = {k: 0 for k in VALUE_STEPS}
    within = {str(d): 0 for d in WITHIN_STEPS}
    statuses = {"new": 0, "changed": 0}
    fits: dict[str, int] = {}
    works: dict[str, int] = {}
    totals = {"value": 0, "within": 0, "status": 0, "region": 0}
    too_soon = elsewhere = 0
    shown = []
    for i in items:
        level = fit_level(i)
        wtype = work_kind(i)
        i["group"] = group_of(i.get("sector"), i.get("sector_kind"))
        i["is_new"] = bool(i.get("published") and i["published"] >= fresh)
        veur = i.get("value_eur")
        fails = set()
        if i["group"] not in shown_groups:
            fails.add("view")
        if not in_region(i.get("region") or "", region):
            fails.add("region")
        if country and i.get("country") != country:
            fails.add("country")
        if i["days_left"] < min_days:
            fails.add("soon")
        if max_days and i["days_left"] > max_days:
            fails.add("within")
        if min_value and not (veur is not None and veur >= min_value):
            fails.add("value")
        if allowed_fit and level not in allowed_fit:
            fails.add("fit")
        if work_type and wtype != work_type:
            fails.add("work")
        if (status == "new" and not i["is_new"]) or (status == "changed" and i.get("status") != "amended"):
            fails.add("status")
        if not fails:
            shown.append(i)
        if fails <= {"view"}:
            groups[i["group"]] += 1
            by_sector[i.get("sector") or "not_icp"] += 1
        if fails <= {"region", "country"}:
            regions[i.get("region") or "unknown"] = regions.get(i.get("region") or "unknown", 0) + 1
            totals["region"] += 1
            elsewhere += "region" in fails
        if fails <= {"country"}:
            countries[i.get("country") or ""] = countries.get(i.get("country") or "", 0) + 1
        if fails <= {"value"}:
            totals["value"] += 1
            for k, step in VALUE_STEPS.items():
                values[k] += veur is not None and veur >= step
        if fails <= {"within"}:
            totals["within"] += 1
            for d in WITHIN_STEPS:
                within[str(d)] += i["days_left"] <= d
        if fails <= {"status"}:
            totals["status"] += 1
            statuses["new"] += i["is_new"]
            statuses["changed"] += i.get("status") == "amended"
        if fails <= {"fit"}:
            fits[level or "waiting"] = fits.get(level or "waiting", 0) + 1
        if fails <= {"work"}:
            works[wtype or "waiting"] = works.get(wtype or "waiting", 0) + 1
        too_soon += fails == {"soon"}

    def key(i: dict[str, Any]) -> tuple:
        level = fit_level(i)
        published = i.get("published") or datetime.min.replace(tzinfo=UTC)
        primary = {"fit": FIT_RANK.get(level or "", 4), "value": -i["value_eur"] if i.get("value_eur") is not None else 1,
                   "newest": -published.timestamp()}.get(sort, 0)
        return (GROUP_RANK[i["group"]], primary, i["deadline"], i["id"])
    shown.sort(key=key)
    regions["core"] = sum(regions.get(r, 0) for r in CORE_REGIONS)
    regions["international"] = sum(n for r, n in regions.items() if r not in (*CORE_REGIONS, "europe", "core"))
    regions["all"] = totals["region"]
    counts = {"total": len(shown), "finance": sum(1 for i in shown if i["group"] in FINANCE_GROUPS),
              "closing_this_week": sum(1 for i in shown if i["days_left"] <= 7), "closing_too_soon": too_soon, "other_regions": elsewhere,
              "new": sum(1 for i in shown if i["is_new"]), "summarised": sum(1 for i in shown if has_summary(i)),
              "waiting_summary": sum(1 for i in shown if i.get("summary_state") == "waiting"),
              "by_sector": by_sector, "icp": sum(groups[g] for g in ICP_GROUPS), "not_icp": groups["other"]}
    facets = {"groups": {**groups, "icp": counts["icp"], "all": sum(groups.values())}, "region": regions, "country": countries,
              "value": {**values, "any": totals["value"]}, "within": {**within, "any": totals["within"]},
              "status": {**statuses, "any": totals["status"]}, "fit": fits, "work_type": works}
    return shown, counts, facets


def _arranged(conn: Any, p: Any, *, q: str, view: str, region: str, country: str, min_days: int, max_days: int, min_value: float, fit: str,
              work_type: str, status: str, sort: str) -> tuple[list[str], list[str], list[dict[str, Any]], dict[str, Any], dict[str, Any], dict[str, Any]]:
    """The list behind ``icp_view`` before a page is cut and hydrated: (search words, CPV prefixes, shown notices, counts, facets, euro rates)."""
    from .tenders import open_tenders
    words, prefixes = split_search(q)
    # Every open notice, light (no summaries yet) and with its CPV codes: only the page shown is hydrated with its summary and facts.
    out = open_tenders(conn, p, q=words, region="", min_days=0, limit=100_000, offset=0, sort="deadline", sector="", hydrated=False, cpv=True)
    items = out["items"]
    if prefixes:
        items = [i for i in items if any(c.startswith(pre) for c in i["cpv"] for pre in prefixes)]
    shown, counts, facets = arrange(items, view=view, region=region, country=country, min_days=min_days, max_days=max_days, min_value=min_value,
                                    fit=fit, work_type=work_type, status=status, sort=sort)
    return words, prefixes, shown, counts, facets, out["eur_rates"]


def icp_matches(conn: Any, p: Any, *, q: str = "", view: str = "icp", region: str = "core", country: str = "", min_days: int = 3, max_days: int = 0,
                min_value: float = 0, fit: str = "", work_type: str = "", status: str = "", sort: str = "fit") -> list[dict[str, Any]]:
    """Every notice ``icp_view`` would list with these filters, light (not hydrated) and unpaged: what a saved search on Tenders matches
    (ri.saved_searches), from the same code as the page."""
    return _arranged(conn, p, q=q, view=view, region=region, country=country, min_days=min_days, max_days=max_days, min_value=min_value, fit=fit,
                     work_type=work_type, status=status, sort=sort)[2]


def icp_view(conn: Any, p: Any, *, q: str = "", view: str = "icp", region: str = "core", country: str = "", min_days: int = 3, max_days: int = 0,
             min_value: float = 0, fit: str = "", work_type: str = "", status: str = "", sort: str = "fit", page: int = 1,
             limit: int = 30) -> dict[str, Any]:
    """The open tenders list by buyer chip (GET /api/tenders?group=...): every open software notice the person may see, matching the search
    (words in the notice and its summary, or a CPV code), then `arrange`d. Each item also says its `group`, whether it `is_new` and its CPV codes."""
    from .tenders import hydrate
    words, prefixes, shown, counts, facets, rates = _arranged(conn, p, q=q, view=view, region=region, country=country, min_days=min_days,
                                                              max_days=max_days, min_value=min_value, fit=fit, work_type=work_type, status=status,
                                                              sort=sort)
    start = (page - 1) * limit
    rows = hydrate(conn, shown[start: start + limit])
    for i in rows:
        i["cpv"] = i["cpv"][:4]
    return {"items": rows, "has_more": start + limit < len(shown), "counts": counts, "facets": facets, "groups": facets["groups"], "view": view,
            "search": {"words": words, "cpv": prefixes}, "eur_rates": rates}
