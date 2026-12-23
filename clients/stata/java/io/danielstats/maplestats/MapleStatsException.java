package io.danielstats.maplestats;

/** A tool, protocol or connection error, with the Stata return code to exit with. */
public final class MapleStatsException extends RuntimeException {
    private static final long serialVersionUID = 1L;

    public static final int BREAK = 1;
    public static final int SYNTAX = 198;
    public static final int TOOL = 498;
    public static final int CONNECTION = 677;

    public final int rc;

    public MapleStatsException(int rc, String message) {
        super(message);
        this.rc = rc;
    }
}
