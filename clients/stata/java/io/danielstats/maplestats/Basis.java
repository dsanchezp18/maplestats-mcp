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
                    + "|dollars, (19|20)\\d\\d\\b(?! ?=)",
            Pattern.CASE_INSENSITIVE | Pattern.UNICODE_CASE);

    // What a title or a member says and a unit does not: "Real GDP", "Unadjusted - constant".
    private static final Pattern REAL_NAME = Pattern.compile(
            "(?<!of )\\breal (gross|net|gdp|domestic product|manufacturing)\\b|real \\(volume\\)|termes réels|valeur réelle"
                    + "|produit intérieur (brut )?(\\(pib\\) )?réel|(^|; ?| - )constante?s?(?= ?(;|$))"
                    + "|chained [^;]{0,20}volume|volume [^;]{0,20}en cha[iî]ne",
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
    private static final Pattern INDEX = Pattern.compile("index|indice|= ?100", Pattern.CASE_INSENSITIVE);
    private static final Pattern MONEY = Pattern.compile("dollar|\\bcents?\\b|\\$|\\bcad\\b|\\busd\\b", Pattern.CASE_INSENSITIVE);

    private Basis() {}

    /** The months of a frequency's periods: 0 for days and weeks, UNKNOWN for anything else. */
    static int months(String frequency) {
        String word = frequency.trim().toLowerCase(Locale.ROOT);
        return word.matches("daily|quotidienne|weekly|hebdomadaire|biweekly|aux 2 semaines") ? 0
                : word.matches("monthly|mensuel(le)?|occasional monthly|occasionnelle mensuelle") ? 1
                : word.matches("bimonthly|aux 2 mois") ? 2
                : word.matches("quarterly|trimestriel(le)?|occasional quarterly|occasionnelle trimestrielle") ? 3
                : word.matches("semi-annual|semestriel(le)?") ? 6
                // A value every few years is that of one year.
                : word.matches("annual(ly)?|yearly|annuel(le)?|every \\d+ years|aux \\d+ ans") ? 12 : UNKNOWN;
    }

    /**
     * Why values in this unit cannot be deflated: "real", "percent", "index" or "other"; "" when
     * they are current money, or nothing says.
     *
     * @param members the names of the series' members, which say constant dollars when the unit does not
     * @param title the table's title, which counts only when neither the unit nor a member says
     */
    public static String problem(String unit, String members, String title) {
        if (PERCENT.matcher(unit).find()) {
            return "percent";
        }
        if (REAL.matcher(unit).find() || constant(members)) {
            return "real";
        }
        if (INDEX.matcher(unit).find() || PRICE_INDEX.matcher(members).find()) {
            return "index";
        }
        if (!unit.isEmpty() && !MONEY.matcher(unit).find()) {
            return "other";
        }

        // A title such as "in current and constant dollars" does not say which one a series is in.
        boolean said = CURRENT.matcher(unit).find() || CURRENT.matcher(members).find();
        return !said && constant(title) && !BOTH.matcher(title).find() ? "real" : "";
    }

    private static boolean constant(String text) {
        return REAL.matcher(text).find() || REAL_NAME.matcher(text).find();
    }

    /** The characteristic: months, problem, two-ended periods, one variable for all the series, unit. */
    static String write(int months, String problem, boolean twoEnds, boolean rows, String unit) {
        return months + "|" + problem + "|" + (twoEnds ? 1 : 0) + "|" + (rows ? 1 : 0) + "|" + unit;
    }

    /** Why deflate stops on a variable. */
    static String refusal(String variable, String problem, String unit) {
        String said = unit.isEmpty() ? "" : " (" + unit + ")";
        switch (problem) {
            case "real":
                return Text.of(variable + " is already in constant or chained dollars: deflating it would count inflation twice",
                        variable + " est déjà en dollars constants ou enchaînés : le déflater compterait l'inflation deux fois");
            case "percent":
                return Text.of(variable + " is a percentage" + said + ", not an amount in current dollars",
                        variable + " est un pourcentage" + said + ", pas un montant en dollars courants");
            case "index":
                return Text.of(variable + " is an index" + said + ", not an amount in current dollars",
                        variable + " est un indice" + said + ", pas un montant en dollars courants");
            case "mixed":
                return Text.of(variable + " holds series of different frequencies: load each frequency by itself, or use if",
                        variable + " contient des séries de fréquences différentes : chargez chaque fréquence à part, ou utilisez if");
            case "unknown":
                return Text.of(variable + ": how long a period each value covers is not known; load more periods",
                        variable + " : la durée de la période de chaque valeur est inconnue ; chargez plus de périodes");
            default:
                return Text.of(variable + " is not an amount of money" + said + ": deflate takes amounts in current dollars",
                        variable + " n'est pas un montant d'argent" + said + " : deflate prend des montants en dollars courants");
        }
    }
}
