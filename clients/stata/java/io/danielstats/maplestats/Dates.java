package io.danielstats.maplestats;

import java.time.DateTimeException;
import java.time.LocalDate;
import java.util.ArrayList;
import java.util.Arrays;
import java.util.HashSet;
import java.util.List;
import java.util.Locale;
import java.util.Set;
import java.util.regex.Matcher;
import java.util.regex.Pattern;

/** Text periods as Stata dates: days, months, quarters, half-years or years since 1960. */
final class Dates {
    private static final Pattern DAY = Pattern.compile("(\\d{4})-(\\d{2})-(\\d{2})");
    private static final Pattern MONTH = Pattern.compile("(\\d{4})-M?(\\d{2})");
    private static final Pattern QUARTER = Pattern.compile("(\\d{4})[- ]?[QT]([1-4])");
    private static final Pattern NAME_QUARTER = Pattern.compile("[QT]([1-4])[ /-](\\d{4})");
    private static final Pattern YEAR = Pattern.compile("(\\d{4})");
    private static final Pattern YEAR_NAME = Pattern.compile("(\\d{4})[ /-](\\p{L}+)");
    private static final Pattern NAME_YEAR = Pattern.compile("(\\p{L}+)[ /-](\\d{4})");
    private static final List<String> MONTHS = Arrays.asList(
            "january", "february", "march", "april", "may", "june", "july", "august", "september", "october",
            "november", "december", "janvier", "février", "mars", "avril", "mai", "juin", "juillet", "août",
            "septembre", "octobre", "novembre", "décembre");
    private static final List<String> SHORT_MONTHS = Arrays.asList(
            "jan", "feb", "mar", "apr", "may", "jun", "jul", "aug", "sep", "oct", "nov", "dec");

    /** The day Stata counts from. */
    private static final LocalDate FIRST = LocalDate.of(1960, 1, 1);

    /** The Stata display format of the unit the values count: %td, %tm, %tq or %ty. */
    final String format;
    final List<Object> values;

    private Dates(String format, List<Object> values) {
        this.format = format;
        this.values = values;
    }

    /** The dates a text variable holds, or null when any value is something else. */
    static Dates of(String name, List<Object> texts, String frequency) {
        boolean period = name.matches("(ref_|reference_)?(period|date|month|quarter|year)");
        for (String format : new String[] {"%td", "%tm", "%tq", "%ty"}) {
            List<Object> values = new ArrayList<>();
            boolean any = false;
            boolean all = true;
            boolean firstDays = true;
            for (Object value : texts) {
                String text = Json.text(value).trim();
                Double date = text.isEmpty() ? null : read(format, text);
                any |= date != null;
                all &= text.isEmpty() || date != null;
                firstDays &= text.isEmpty() || text.endsWith("-01");
                values.add(date);
            }
            if (!any || !all) {
                continue;
            }
            String unit = unit(frequency);

            // "2009-10" is October in a monthly or quarterly series, and a fiscal year elsewhere.
            boolean months = unit != null && !unit.equals("%ty");
            if (format.equals("%ty") && !period || format.equals("%tm") && !months && fiscalYears(texts)) {
                return null;
            }

            // Statistics Canada dates a month or a quarter by its first day, or by its first month.
            boolean days = format.equals("%td") && firstDays;
            if (period && unit != null && (days || format.equals("%tm") && !unit.equals("%tm"))) {
                List<Object> coarse = new ArrayList<>();
                for (Object value : values) {
                    coarse.add(value == null ? null : convert(unit, days
                            ? FIRST.plusDays(((Double) value).longValue()) : FIRST.plusMonths(((Double) value).longValue())));
                }
                return new Dates(unit, coarse);
            }
            return new Dates(format, values);
        }
        return null;
    }

    /**
     * "2024-25" is a fiscal year, and so may "2011-12" be: such a variable stays text.
     *
     * <p>So do ranges of several years, "2001-06" and "2006-11": two or more, equally long.
     */
    private static boolean fiscalYears(List<Object> texts) {
        Set<String> different = new HashSet<>();
        Set<Integer> spans = new HashSet<>();
        for (Object value : texts) {
            String text = Json.text(value).trim();
            Matcher found = MONTH.matcher(text);
            if (text.isEmpty()) {
                continue;
            }
            if (!found.matches() || text.contains("M")) {
                return false;
            }
            different.add(text);
            spans.add(Integer.parseInt(found.group(2)) - Integer.parseInt(found.group(1)) % 100);
        }
        int span = spans.size() == 1 ? spans.iterator().next() : 0;
        return span == 1 || span > 1 && different.size() > 1;
    }

    /** The format of a frequency's periods, or null for days and anything else. */
    static String unit(String frequency) {
        switch (Basis.months(frequency)) {
            case 1:
                return "%tm";
            case 3:
                return "%tq";
            case 6:
                return "%th";
            case 12:
                return "%ty";
            default:
                return null;
        }
    }

    private static Double convert(String format, LocalDate date) {
        int years = date.getYear() - 1960;
        switch (format) {
            case "%tm":
                return (double) (years * 12 + date.getMonthValue() - 1);
            case "%tq":
                return (double) (years * 4 + (date.getMonthValue() - 1) / 3);
            case "%th":
                return (double) (years * 2 + (date.getMonthValue() - 1) / 6);
            case "%ty":
                return (double) date.getYear();
            default:
                return (double) (date.toEpochDay() - LocalDate.of(1960, 1, 1).toEpochDay());
        }
    }

    private static Double read(String format, String text) {
        try {
            Matcher found;
            switch (format) {
                case "%td":
                    return DAY.matcher(text).matches() ? convert(format, LocalDate.parse(text)) : null;
                case "%tm":
                    found = MONTH.matcher(text);
                    if (found.matches()) {
                        return month(found.group(1), Integer.parseInt(found.group(2)));
                    }
                    found = YEAR_NAME.matcher(text);
                    if (found.matches()) {
                        return month(found.group(1), named(found.group(2)));
                    }
                    found = NAME_YEAR.matcher(text);
                    return found.matches() ? month(found.group(2), named(found.group(1))) : null;
                case "%tq":
                    found = QUARTER.matcher(text);
                    if (found.matches()) {
                        return month(found.group(1), 1) / 3 + Integer.parseInt(found.group(2)) - 1;
                    }
                    found = NAME_QUARTER.matcher(text);
                    return found.matches()
                            ? month(found.group(2), 1) / 3 + Integer.parseInt(found.group(1)) - 1 : null;
                default:
                    return YEAR.matcher(text).matches() ? Double.valueOf(text) : null;
            }
        } catch (DateTimeException error) {
            return null;
        }
    }

    private static Double month(String year, int month) {
        return convert("%tm", LocalDate.of(Integer.parseInt(year), month, 1));
    }

    /** The month's number, or 0, which no date has. */
    private static int named(String month) {
        String word = month.toLowerCase(Locale.ROOT);
        int at = Math.max(MONTHS.indexOf(word), SHORT_MONTHS.indexOf(word));
        return at < 0 ? 0 : at % 12 + 1;
    }
}
