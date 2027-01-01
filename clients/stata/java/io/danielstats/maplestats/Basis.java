package io.danielstats.maplestats;

import java.util.Locale;
import java.util.regex.Pattern;

/**
 * What deflate needs to know of a variable's values: the months each one covers and whether they
 * are amounts of current money. Kept in the variable's characteristic maplestats_basis.
 */
public final class Basis {
    static final int MIXED = -2;
    static final int UNKNOWN = -1;

    private static final Pattern REAL = Pattern.compile(
            "constant (\\(?\\d{4}\\)? )?(dollars|prices)|\\d{4}\\)? constant"
                    + "|\\b(dollars|prix)\\b[^;]{0,40}\\b(constants|encha[iî]n)"
                    + "|chained[ -]\\(?\\d{4}|chained dollars|inflation-adjusted \\(real\\)"
                    + "|\\b(19|20)\\d\\d dollars(?! (and|or|to)\\b)|dollars (de|du) (19|20)\\d\\d"
                    + "|dollars, (19|20)\\d\\d\\b(?! ?=)"
                    + "|\\bat (19|20)\\d\\d (\\w+ )?prices|(?<!\\d)(19|20)\\d\\d (constant )?prices\\b"
                    + "|\\bprix (d[eu] (base|marché) )?(constants )?(de|du) (l'année )?(19|20)\\d\\d\\b",
            Pattern.CASE_INSENSITIVE | Pattern.UNICODE_CASE);

    // What a title or a member says and a unit does not: "Real GDP", "Unadjusted - constant".
    private static final Pattern REAL_NAME = Pattern.compile(
            "(?<!of )\\breal (gross|net|gdp|domestic product|manufacturing)\\b|real \\(volume\\)|termes réels|valeur réelle"
                    + "|produit intérieur (brut )?(\\(pib\\) )?réel|(^|; ?| - )constante?s?(?= ?(;|$))"
                    + "|chained [^;]{0,20}volume|volume [^;]{0,20}en cha[iî]ne"
                    + "|(?<!price and )\\bvolume ind(ex|ices)|\\bindices? de volume",
            Pattern.CASE_INSENSITIVE | Pattern.UNICODE_CASE);

    // 20-10-0005 gives its price index the unit "Dollars".
    private static final Pattern PRICE_INDEX = Pattern.compile(
            "chained price index|indice fisher en cha[iî]ne des prix", Pattern.CASE_INSENSITIVE | Pattern.UNICODE_CASE);
    private static final Pattern CURRENT = Pattern.compile(
            "\\bcurrent (\\w+ )?(dollars?|prices?)\\b|\\b(dollars|prix)\\b[^;]{0,40}\\bcourants\\b"
                    + "|(^|; ?| - )(current|courante?s?)(?= ?(;|$))",
            Pattern.CASE_INSENSITIVE | Pattern.UNICODE_CASE);
    private static final Pattern BOTH = Pattern.compile("\\b(current|courants)\\b", Pattern.CASE_INSENSITIVE);
    private static final Pattern PERCENT = Pattern.compile("percent|pourcent|%", Pattern.CASE_INSENSITIVE);

    // Valet gives the commodity price index no unit, only its name (BCPI, IPPB in French).
    private static final Pattern INDEX = Pattern.compile("index|indice|= ?100|\\b(bcpi|ippb)\\b", Pattern.CASE_INSENSITIVE);
    private static final Pattern VOLUME = Pattern.compile("\\bvolume\\b", Pattern.CASE_INSENSITIVE);
    private static final Pattern PRICE = Pattern.compile("\\b(price|prix)\\b", Pattern.CASE_INSENSITIVE);
    private static final Pattern MONEY = Pattern.compile("dollar|\\bcents?\\b(?! (douze )?livres)|\\$|\\bcad\\b|\\busd\\b",
            Pattern.CASE_INSENSITIVE);

    // Units that name dollars and are not an amount of them: a quantity per dollar, an exchange rate.
    private static final Pattern RATIO = Pattern.compile(
            "\\b(per|par) ([\\w.,$']+ ){0,3}dollars?\\b|per unit of foreign currency|dollars? canadiens? par unité"
                    + "|^(canadian dollars per|dollars canadiens par) (?!hundredweight|quintal|poids|metric|tonne"
                    + "|kilogram|litre|hour|heure|person|capita|habitant|head|t[êe]te)",
            Pattern.CASE_INSENSITIVE | Pattern.UNICODE_CASE);

    private Basis() {}

    /** The months of a frequency's periods: 0 for days and weeks, UNKNOWN for anything else. */
    static int months(String frequency) {
        String word = frequency.trim().toLowerCase(Locale.ROOT);
        return word.matches("(business )?daily|quotidienne?|weekly|hebdomadaire|biweekly|aux 2 semaines") ? 0
                : word.matches("monthly|mensuel(le)?|occasional monthly|occasionnelle mensuelle") ? 1
                : word.matches("bimonthly|aux 2 mois") ? 2
                : word.matches("quarterly|trimestriel(le)?|occasional quarterly|occasionnelle trimestrielle") ? 3
                : word.matches("semi-annual|semestriel(le)?") ? 6
                // A value every few years is that of one year.
                : word.matches("annual(ly)?|yearly|annuel(le)?|every \\d+ years|aux \\d+ ans") ? 12 : UNKNOWN;
    }

    /**
     * What to warn of when values in this unit are deflated: "real", "percent", "index", "other"
     * (a count, a ratio) or "unit", when the source gives none; "" for an amount of money.
     *
     * @param members the names of the series' members, which say constant dollars when the unit does not
     * @param title the table's title, which counts only when neither the unit nor a member says
     */
    public static String problem(String unit, String members, String title) {
        String said = unit.replaceAll("[\\s\\u00a0\\u202f]+", " ").trim();
        if (PERCENT.matcher(said).find()) {
            return "percent";
        }
        if (RATIO.matcher(said).find()) {
            return "other";
        }
        if (REAL.matcher(said).find() || constant(members)) {
            return "real";
        }
        if (PRICE_INDEX.matcher(members).find()) {
            return "index";
        }
        if (INDEX.matcher(said).find() || said.isEmpty() && INDEX.matcher(members).find()) {
            String about = VOLUME.matcher(members).find() ? members : title;
            return VOLUME.matcher(about).find() && !PRICE.matcher(about).find() ? "real" : "index";
        }
        if (!said.isEmpty() && !MONEY.matcher(said).find()) {
            return "other";
        }

        // A title such as "in current and constant dollars" does not say which one a series is in.
        boolean current = CURRENT.matcher(said).find() || CURRENT.matcher(members).find();
        if (!current && constant(title)) {
            return BOTH.matcher(title).find() ? "unit" : "real";
        }
        return said.isEmpty() ? "unit" : "";
    }

    private static boolean constant(String text) {
        return REAL.matcher(text).find() || REAL_NAME.matcher(text).find();
    }

    /** The characteristic: months, problem, two-ended periods, one variable for all the series, unit. */
    static String write(int months, String problem, boolean twoEnds, boolean rows, String unit) {
        return months + "|" + problem + "|" + (twoEnds ? 1 : 0) + "|" + (rows ? 1 : 0) + "|" + unit;
    }

    /** What deflate says of a variable that it deflates all the same. */
    static String warning(String variable, String problem, String unit, boolean some) {
        String who = variable + (some ? Text.of(" (some of its series)", " (certaines de ses séries)") : "");
        String said = unit.isEmpty() ? "" : Text.of(" (unit: " + unit + ")", " (unité : " + unit + ")");
        switch (problem) {
            case "real":
                return Text.of(who + " is already in constant dollars or a volume: this takes out inflation twice",
                        who + " est déjà en dollars constants ou un volume : ceci retire l'inflation deux fois");
            case "unit":
                return Text.of("the unit of " + who + " is unknown: check that it is in current dollars",
                        "l'unité de " + who + " est inconnue : vérifiez qu'elle est en dollars courants");
            default:
                return Text.of(who + " is not an amount of money" + said, who + " n'est pas un montant d'argent" + said);
        }
    }
}
