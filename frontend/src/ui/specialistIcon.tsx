import type { Specialist } from "../api/types.ts";
import { GlobeIcon, GuideIcon, HotelIcon, WeatherIcon } from "./icons.tsx";

export function SpecialistIcon({ specialist }: { specialist: Specialist }) {
  switch (specialist) {
    case "guide":
      return <GuideIcon />;
    case "web":
      return <GlobeIcon />;
    case "weather":
      return <WeatherIcon />;
    case "hotel":
      return <HotelIcon />;
  }
}
