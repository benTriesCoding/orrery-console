// Returned by a FormDrawer's onSubmit to keep the drawer open without "Saved": the values
// were accepted for a step before the real save (e.g. the estimated wait of a call, shown
// before the user confirms it).
export const STAY_OPEN = Symbol("stay-open");
