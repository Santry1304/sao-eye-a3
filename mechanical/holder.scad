// A3 prototype holder. Units mm; x right, y down in PCB FRONT view.
carrier_mm = [40.0, 38.0, 1.6];
carrier_holes = [[2.5, 2.5], [37.5, 2.5], [2.5, 35.5], [37.5, 35.5]];
carrier_hole_mm = 2.2;
printed_screw_hole_mm = 2.4;
rail_mm = 4.5;
lcd_origin = [5.0, 4.5];
lcd_mm = [30.0, 24.04];
lcd_holes = [[2.6, 2.67], [27.4, 2.67], [2.6, 21.47], [27.4, 21.47]];
lcd_hole_mm = 2.0;
lcd_thickness_assumed = 1.6;
lcd_underside_parts_max = 3.0;
lcd_front_keepout_y = [4.8, 19.3];
locating_pin_mm = 1.6;
pin_height_mm = 1.65;
lcd_free_gap_mm = 0.25;
spacer_mm = 6.0;
tray_mm = 2.5;
cap_mm = 2.0;
support_radius_mm = 1.9;
cap_corner_radius_mm = 1.65;
carrier_front_parts_max = 2.0;
carrier_rear_fastener_radius_max = 2.0;
carrier_screw_length_mm = 18;
nut_height_assumed = 1.6;
part = "tray";
$fn=64;

W=carrier_mm[0]; H=carrier_mm[1];
C=carrier_holes;
L=[for (p=lcd_holes) [lcd_origin[0]+p[0],lcd_origin[1]+p[1]]];
module profile(rad) {
 difference() {
  intersection() {
   union() {
    square([rail_mm,H]);translate([W-rail_mm,0])square([rail_mm,H]);square([W,rail_mm]);
    for(p=L) {
     translate(p)circle(r=rad);
     if(p[0]<W/2)translate([rail_mm-0.2,p[1]-rad])square([p[0]-rail_mm+0.2,rad*2]);
     else translate([p[0],p[1]-rad])square([W-rail_mm+0.2-p[0],rad*2]);
    }
   }
   polygon([[2,0],[38,0],[40,2],[40,36],[38,38],[2,38],[0,36],[0,2]]);
  }
  for(p=C)translate(p)circle(d=printed_screw_hole_mm);
 }
}
module tray() {
 union() {
  linear_extrude(tray_mm)profile(support_radius_mm);
  for(p=L)translate([p[0],p[1],tray_mm])cylinder(h=pin_height_mm,d=locating_pin_mm);
  for(p=C)translate([p[0],p[1],tray_mm])difference(){
   cylinder(h=lcd_thickness_assumed+lcd_free_gap_mm,d=4.3);
   translate([0,0,-0.1])cylinder(h=lcd_thickness_assumed+lcd_free_gap_mm+0.2,d=printed_screw_hole_mm);
  }
 }
}
if(part=="tray")tray();
else if(part=="retainer")linear_extrude(cap_mm)profile(cap_corner_radius_mm);
else if(part=="assembly"){
 color("teal")translate([0,0,-carrier_mm[2]])cube(carrier_mm);
 translate([0,0,spacer_mm])tray();
 color("navy")translate([lcd_origin[0],lcd_origin[1],spacer_mm+tray_mm])cube([lcd_mm[0],lcd_mm[1],lcd_thickness_assumed]);
 translate([0,0,spacer_mm+tray_mm+lcd_thickness_assumed+lcd_free_gap_mm])linear_extrude(cap_mm)profile(cap_corner_radius_mm);
}
