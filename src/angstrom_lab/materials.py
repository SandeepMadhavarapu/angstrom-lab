"""Reference thermal properties for common rod materials, with their sources.

Diffusivity is computed as alpha = k / (rho * c) from published room-temperature
values. These are the "true" values the simulator uses, and the numbers a real
measurement should be compared against. Handbook values for alloys vary by a
few percent with temper and supplier, which is itself a reason to measure.
"""

from __future__ import annotations

from dataclasses import dataclass


@dataclass(frozen=True)
class Material:
    key: str
    name: str
    conductivity: float      # k, W/(m K)
    density: float           # rho, kg/m^3
    specific_heat: float     # c, J/(kg K)
    sources: tuple[str, ...]

    @property
    def diffusivity(self) -> float:
        """alpha = k / (rho c), m^2/s"""
        return self.conductivity / (self.density * self.specific_heat)


MATERIALS: dict[str, Material] = {m.key: m for m in [
    Material(
        "aluminium-6061", "Aluminium 6061-T6", 167.0, 2700.0, 896.0,
        ("ASM Material Data Sheet, Aluminum 6061-T6 (k = 167 W/m-K typical at 77 F, "
         "rho = 2.70 g/cc, c = 0.896 J/g-C), asm.matweb.com",),
    ),
    Material(
        "copper-c110", "Copper C11000 (ETP)", 391.0, 8910.0, 385.0,
        ("Copper Development Association, alloy C11000 (k = 226 Btu/ft-hr-F = 391 W/m-K, "
         "specific gravity 8.91, c = 0.092 Btu/lb-F = 385 J/kg-K, all at 68 F), "
         "alloys.copper.org/alloy/C11000",),
    ),
    Material(
        "brass-c360", "Brass C36000 (free-cutting)", 115.0, 8490.0, 380.0,
        ("C36000 data sheet (k = 115 W/m-K and rho = 8.49 g/cc at 20 C), ezlok.com/brass-properties",
         "MakeItFrom, UNS C36000 (c = 380 J/kg-K)"),
    ),
    Material(
        "steel-1018", "Steel AISI 1018", 51.9, 7870.0, 486.0,
        ("MatWeb, AISI 1018 Steel, cold drawn (k = 51.9 W/m-K, rho = 7.87 g/cc, "
         "c = 0.486 J/g-C)",),
    ),
]}
