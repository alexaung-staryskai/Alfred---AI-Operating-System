---
name: Weather
description: Current weather and the forecast for any place, from Open-Meteo (free, no account). Asks before it looks.
keywords: weather, temperature, forecast, raining, rainy, umbrella, sunny, cloudy, thunderstorm, humid, humidity, windy, degrees, celsius, haze, hot today, cold today
permissions: get_weather, asks you first; only the place name is sent
---
When the user asks about the weather or the temperature:
- Call get_weather with the place they named. If they named no place and memory has no home city, ask which place with ask_user.
- Use days 1 for "today" or "now", 2 for "tomorrow", up to 7 for "this week".
- Answer with what the tool returned: the temperature now in °C, what the sky is like, and the rain chance. Add the day's low and high for "today".
- Say it is from Open-Meteo and give the local time of the reading. Never guess a temperature or invent a forecast.
- If the lookup fails or the user says no, say you could not get the weather and why, in one line.
