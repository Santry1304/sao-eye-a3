// SAO EYE A3 · rear-loading 45-degree frame, fitting revision.
// Exported with the visible face on the build plate; do not flip for printing.
// The assembled Z=0 datum is the top of the original LCD retainer.

/* [Measurements] */
part = "holder"; // [holder,assembly]
lens_center_x = 18.89; // From the left edge of the SAO carrier, viewed from the front.
lens_center_y = 16.50; // From the top edge of the SAO carrier, viewed from the front.
// For a 5 mm target gap, add (5.00 - measured_gap) to the current foot height.
foot_height = 4.06; // R3 shortened by one 1.60 mm mounting nut.

/* [Hidden] */
lift = 1;
lens = [29.9,19.9];
pocket = [30.4,20.4];
window = [28.6,18.6];
outside = [33.3,23.3];
center = [lens_center_x,lens_center_y];
arm_tip_offset = center-[21.39,16.50]; // Move the oval ends of the arms with the lens seat.
holes = [[2.5,2.5],[37.5,2.5],[2.5,35.5],[37.5,35.5]];
arm_d = 4.4;
screw_d = 2.4;
radial_run = (pocket[0]-window[0])/2;
taper_height = 0.91;
// Original taper coordinates. The narrow end now starts at the print bed.
taper_hi = lift+taper_height*(pocket[0]-lens[0])/(2*radial_run);
taper_lo = taper_hi-taper_height;
top = lift+1.6;
arm_h = 1.6;
mouth_delta = 0.4; // diametral relief on the rear insertion side
mouth_h = 0.28;
eps = 0.012;
$fn=64;

assert(taper_lo>0 && taper_height>=radial_run);
assert(foot_height>=max(arm_h,top-taper_lo),
       "This measurement would put the rear of the oval below the mounting plane.");
assert(abs(radial_run-(pocket[1]-window[1])/2)<0.0001);
assert(window[0]<lens[0] && lens[0]<pocket[0] && window[1]<lens[1] && lens[1]<pocket[1]);

module oval(d){scale([d[0]/2,d[1]/2])circle(1,$fn=192);}
module disk(c,d,z){translate([c[0],c[1],z])linear_extrude(eps)oval(d);}
module strut(a,b){hull(){translate(a)circle(d=arm_d);translate(b)circle(d=arm_d);}}
module route(v){for(i=[0:len(v)-2])strut(v[i],v[i+1]);}
module outline(){polygon([[2,0],[38,0],[40,2],[40,36],[38,38],[2,38],[0,36],[0,2]]);}
module arms(){
    intersection(){
        outline();
        union(){
            route([[2.5,2.5],[2.5,8.0],[8.2,9.4]+arm_tip_offset]);
            route([[37.5,2.5],[37.5,8.0],[29.2,9.4]+arm_tip_offset]);
            route([[2.5,35.5],[2.5,26.7],[7.9,23.2]+arm_tip_offset]);
            route([[37.5,35.5],[37.5,26.7],[29.5,23.2]+arm_tip_offset]);
        }
    }
}
module feet(){
    intersection(){outline();union(){for(p=holes)translate(p)circle(d=arm_d);}}
}
module aperture(c){
    union(){
        // Continuous cone, without any projecting shelf.
        hull(){disk(c,window,taper_lo-eps);disk(c,pocket,taper_hi);}
        translate([c[0],c[1],taper_hi])linear_extrude(top-taper_hi+2*eps)oval(pocket);
        // Widen the rear entry by 0.2 mm on each side.
        hull(){disk(c,pocket,top-mouth_h-eps);disk(c,pocket+[mouth_delta,mouth_delta],top);}
    }
}
// Construct directly on the bed, with XY still in the board's front view.
module holder(){
    difference(){
        union(){
            translate(center)linear_extrude(top-taper_lo)oval(outside);
            linear_extrude(arm_h)arms();
            linear_extrude(foot_height)feet();
        }
        translate([0,0,-taper_lo])aperture(center);
        for(p=holes)translate([p[0],p[1],-eps])cylinder(h=foot_height+2*eps,d=screw_d);
        // Small orientation marks on the outer edges of the button-side arms.
        for(x=[.28,39.72])translate([x,30,-eps])cylinder(h=foot_height+2*eps,r=.65);
    }
}

if(part=="holder")translate([0,38,0])mirror([0,1,0])holder();
else if(part=="assembly")translate([0,0,foot_height])mirror([0,0,1])holder();
else assert(false,"Unknown part");
