package io.danielstats.maplestats;

import java.util.HashSet;
import java.util.Set;
import java.util.regex.Matcher;
import java.util.regex.Pattern;

/** The periods that year(), month() and qtr() keep of the range that was asked for. */
final class Periods {
    private static final Pattern DATE = Pattern.compile("(\\d{4})(?:-?M?(\\d{2})|[- ]?[QT]([1-4]))?.*");

    private final Set<Integer> years = new HashSet<>();
    private final Set<Integer> months = new HashSet<>();

    /** "month" or "qtr" when typed, else "". */
    private final String option;

    /** The options as typed, for the notes, or "" when every period is kept. */
    final String typed;

    /** From "2020 2022|10 11 12|qtr|year(2020 2022) qtr(4)", as maplestats_period writes it. */
    Periods(String text) {
        String[] parts = text.split("\\|", -1);
        typed = parts.length == 4 ? parts[3] : "";
        option = parts.length == 4 ? parts[2] : "";
        if (!typed.isEmpty()) {
            Options.words(parts[0]).forEach(year -> years.add(Integer.valueOf(year)));
            Options.words(parts[1]).forEach(month -> months.add(Integer.valueOf(month)));
        }
    }

    boolean keeps(String date) {
        if (typed.isEmpty()) {
            return true;
        }
        Matcher found = DATE.matcher(date);
        if (!found.matches() || !years.contains(Integer.valueOf(found.group(1)))) {
            return false;
        }
        int month = found.group(2) != null ? Integer.parseInt(found.group(2))
                : found.group(3) != null ? Integer.parseInt(found.group(3)) * 3 - 2 : 1;
        return months.isEmpty() || months.contains(month);
    }

    /** Stops when the periods are longer than a month for month(), or than a quarter for qtr(). */
    void check(String frequency) {
        int length = Basis.months(frequency);
        if (option.equals("month") && length > 1 || option.equals("qtr") && length > 3) {
            String word = length == 3 ? Text.of("quarterly", "trimestrielles")
                    : length == 6 ? Text.of("semi-annual", "semestrielles") : Text.of("annual", "annuelles");
            throw new MapleStatsException(MapleStatsException.SYNTAX, Text.of(
                    "option " + option + "(): these data are " + word + "; leave it out"
                            + (length == 3 ? ", or type qtr()" : " and keep year()"),
                    "option " + option + "() : ces données sont " + word + " ; retirez-la"
                            + (length == 3 ? ", ou tapez qtr()" : " et gardez year()")));
        }
    }

    static MapleStatsException none(String typed) {
        return new MapleStatsException(2000, Text.of("no observations in ", "aucune observation pour ") + typed);
    }
}
