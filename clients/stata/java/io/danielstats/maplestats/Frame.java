package io.danielstats.maplestats;

import java.math.BigInteger;
import java.util.ArrayList;
import java.util.Arrays;
import java.util.HashSet;
import java.util.LinkedHashSet;
import java.util.List;
import java.util.Map;
import java.util.Set;

/** Rows as Stata variables: a valid name, a label, and numeric or string values. */
public final class Frame {
    private static final int MAX_NAME = 32;

    // Largest whole number a Stata double holds exactly.
    private static final long MAX_EXACT = 9007199254740992L;

    private static final Set<String> RESERVED = new HashSet<>(Arrays.asList(
            "byte", "double", "float", "if", "in", "int", "long", "strl", "using", "with"));

    /** One variable. Values are Double or null when numeric, String or null otherwise. */
    public static final class Column {
        public final String name;
        public final String source;
        public final boolean numeric;
        public final List<Object> values = new ArrayList<>();

        /** A date format such as %tm, or null. */
        public String format = null;

        private Column(String name, String source, boolean numeric) {
            this.name = name;
            this.source = source;
            this.numeric = numeric;
        }
    }

    public final List<Column> columns = new ArrayList<>();
    public final int rows;

    public Frame(List<Map<String, Object>> records) {
        rows = records.size();
        Set<String> sources = new LinkedHashSet<>();
        records.forEach(record -> sources.addAll(record.keySet()));
        List<String> names = variableNames(Tidy.cleanNames(sources));
        int position = 0;
        for (String source : sources) {
            boolean numeric = isNumeric(records, source);
            Column column = new Column(names.get(position++), source, numeric);
            for (Map<String, Object> record : records) {
                Object value = record.get(source);
                column.values.add(value == null ? null : numeric ? number(value) : Json.text(value));
            }
            columns.add(column);
        }
    }

    /** Turns the text variables that hold dates into Stata dates. */
    public void convertDates(String frequency) {
        for (int i = 0; i < columns.size(); i++) {
            Column text = columns.get(i);
            Dates dates = text.numeric ? null : Dates.of(text.name, text.values, frequency);
            if (dates != null) {
                Column column = new Column(text.name, text.source, true);
                column.values.addAll(dates.values);
                column.format = dates.format;
                columns.set(i, column);
            }
        }
    }

    /** The variable of each series, by the number or name it was asked with, or ".". */
    public List<String> named(List<String> series) {
        List<String> found = new ArrayList<>();
        for (String id : series) {
            String key = id.matches("[vV]?[0-9]+") ? "v" + id.replaceFirst("^[vV]?0*", "") : id;
            found.add(columns.stream()
                    .filter(column -> column.source.equalsIgnoreCase(key)
                            || column.source.equalsIgnoreCase("values." + key))
                    .map(column -> column.name).findFirst().orElse("."));
        }
        return found;
    }

    /** The variable that dates the rows, as a Stata date or a year, or "". */
    public String time() {
        for (String name : Shape.TIME) {
            for (Column column : columns) {
                if (column.name.equals(name) && (column.format != null || column.numeric && name.equals("year"))) {
                    return name;
                }
            }
        }
        return "";
    }

    /** The variable that tells several series apart, or "" when there is one series. */
    public String panel() {
        for (String name : Shape.SERIES) {
            for (Column column : columns) {
                if (column.name.equals(name)) {
                    return new HashSet<>(column.values).size() > 1 ? name : "";
                }
            }
        }
        return "";
    }

    /** Names Stata accepts: 32 characters at most, no leading digit, no reserved word. */
    static List<String> variableNames(List<String> names) {
        Set<String> taken = new LinkedHashSet<>();
        for (String name : names) {
            String valid = Character.isDigit(name.charAt(0)) ? "_" + name : name;
            valid = RESERVED.contains(valid) || valid.matches("str[0-9]+") ? valid + "_" : valid;
            String candidate = cut(valid, MAX_NAME);
            for (int number = 2; !taken.add(candidate); number++) {
                String suffix = "_" + number;
                candidate = cut(valid, MAX_NAME - suffix.length()) + suffix;
            }
        }
        return new ArrayList<>(taken);
    }

    private static String cut(String name, int length) {
        return name.length() <= length ? name : name.substring(0, length);
    }

    /**
     * Whether every value is a number, or every value is true or false.
     *
     * <p>A column that is null on every row is numeric, so it appends to the same column when a
     * later call has values. Whole numbers too long for a double stay text.
     */
    private static boolean isNumeric(List<Map<String, Object>> records, String source) {
        boolean numbers = true;
        boolean booleans = true;
        for (Map<String, Object> record : records) {
            Object value = record.get(source);
            if (value != null) {
                boolean tooLong = value instanceof BigInteger
                        || value instanceof Long && Math.abs((Long) value) > MAX_EXACT;
                numbers &= value instanceof Number && !tooLong;
                booleans &= value instanceof Boolean;
            }
        }
        return numbers || booleans;
    }

    private static Double number(Object value) {
        return value instanceof Boolean ? ((Boolean) value ? 1.0 : 0.0) : ((Number) value).doubleValue();
    }
}
