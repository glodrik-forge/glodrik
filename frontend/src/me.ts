import { createContext } from "react";
import type { User } from "./api";

/** The signed-in user, loaded from /api/me once signed in. */
export const MeContext = createContext<User | null>(null);
