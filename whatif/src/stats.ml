(* The statistics of the analysis, written again in OCaml so that the two
   implementations can check each other. Every function mirrors one in
   src/kgr/analysis.py, and the tests compare their outputs. *)

let mean a = Array.fold_left ( +. ) 0. a /. float_of_int (Array.length a)

(* Ranks from 1 to n, tied values sharing the average of their ranks. *)
let ranks (v : float array) : float array =
  let n = Array.length v in
  let idx = Array.init n (fun i -> i) in
  Array.stable_sort (fun i j -> compare v.(i) v.(j)) idx;
  let r = Array.make n 0. in
  let i = ref 0 in
  while !i < n do
    let j = ref !i in
    while !j + 1 < n && v.(idx.(!j + 1)) = v.(idx.(!i)) do incr j done;
    let avg = float_of_int (!i + !j + 2) /. 2. in
    for k = !i to !j do r.(idx.(k)) <- avg done;
    i := !j + 1
  done;
  r

let pearson (x : float array) (y : float array) : float =
  let mx = mean x and my = mean y in
  let sxy = ref 0. and sxx = ref 0. and syy = ref 0. in
  Array.iteri (fun i xi ->
      let a = xi -. mx and b = y.(i) -. my in
      sxy := !sxy +. a *. b; sxx := !sxx +. a *. a; syy := !syy +. b *. b) x;
  let d = sqrt (!sxx *. !syy) in
  if d > 0. then !sxy /. d else nan

let spearman x y = pearson (ranks x) (ranks y)

let rec factorial n = if n <= 1 then 1. else float_of_int n *. factorial (n - 1)

(* p_min = 2 prod(t_j!) / n!, the floor of the two sided permutation p value. *)
let smallest_p_closed (x : float array) : float =
  let tbl = Hashtbl.create 8 in
  Array.iter (fun v -> Hashtbl.replace tbl v (1 + try Hashtbl.find tbl v with Not_found -> 0)) x;
  if Hashtbl.length tbl < 2 then invalid_arg "all rates are equal";
  let prod = Hashtbl.fold (fun _ t acc -> acc *. factorial t) tbl 1. in
  2. *. prod /. factorial (Array.length x)

(* Student's t through the regularised incomplete beta function (Lentz's continued fraction). *)
let betacf a b x =
  let tiny = 1e-300 in
  let fix d = if abs_float d < tiny then tiny else d in
  let qab = a +. b and qap = a +. 1. and qam = a -. 1. in
  let c = ref 1. and d = ref (1. /. fix (1. -. qab *. x /. qap)) in
  let h = ref !d and m = ref 1 and continue = ref true in
  while !continue && !m < 300 do
    let mf = float_of_int !m in
    let m2 = 2. *. mf in
    let aa = mf *. (b -. mf) *. x /. ((qam +. m2) *. (a +. m2)) in
    d := 1. /. fix (1. +. aa *. !d); c := fix (1. +. aa /. !c); h := !h *. !d *. !c;
    let aa = -.(a +. mf) *. (qab +. mf) *. x /. ((a +. m2) *. (qap +. m2)) in
    d := 1. /. fix (1. +. aa *. !d); c := fix (1. +. aa /. !c);
    let delta = !d *. !c in
    h := !h *. delta;
    if abs_float (delta -. 1.) < 1e-12 then continue := false;
    incr m
  done;
  !h

let lgamma x = (* Lanczos approximation, accurate to about 1e-13 for x > 0 *)
  let g = 7. and c = [| 0.99999999999980993; 676.5203681218851; -1259.1392167224028; 771.32342877765313;
                        -176.61502916214059; 12.507343278686905; -0.13857109526572012;
                        9.9843695780195716e-6; 1.5056327351493116e-7 |] in
  let x = x -. 1. in
  let a = ref c.(0) and t = x +. g +. 0.5 in
  for i = 1 to 8 do a := !a +. c.(i) /. (x +. float_of_int i) done;
  0.5 *. log (2. *. Float.pi) +. (x +. 0.5) *. log t -. t +. log !a

let t_cdf t df =
  if t = 0. then 0.5
  else
    let df = float_of_int df in
    let x = df /. (df +. t *. t) and a = df /. 2. and b = 0.5 in
    let front = exp (lgamma (a +. b) -. lgamma a -. lgamma b +. a *. log x +. b *. log (1. -. x)) in
    let ibeta =
      if x < (a +. 1.) /. (a +. b +. 2.) then front *. betacf a b x /. a
      else 1. -. front *. betacf b a (1. -. x) /. b in
    if t > 0. then 1. -. 0.5 *. ibeta else 0.5 *. ibeta

let t_quantile q df =
  let lo = ref (-1000.) and hi = ref 1000. in
  for _ = 1 to 200 do
    let mid = (!lo +. !hi) /. 2. in
    if t_cdf mid df < q then lo := mid else hi := mid
  done;
  (!lo +. !hi) /. 2.

type slope = { b : float; lo : float; hi : float; scatter : float }

(* Least squares slope of log10 size on log10 rate, with its Student t interval. *)
let exponent ?(level = 0.95) (rates : float array) (sizes : float array) : slope =
  let x = Array.map log10 rates and y = Array.map log10 sizes in
  let n = Array.length x in
  let mx = mean x and my = mean y in
  let sxx = Array.fold_left (fun acc v -> acc +. (v -. mx) ** 2.) 0. x in
  let sxy = ref 0. in
  Array.iteri (fun i v -> sxy := !sxy +. (v -. mx) *. (y.(i) -. my)) x;
  let b = !sxy /. sxx in
  let a = my -. b *. mx in
  let rss = ref 0. in
  Array.iteri (fun i v -> rss := !rss +. (y.(i) -. a -. b *. v) ** 2.) x;
  let s = sqrt (!rss /. float_of_int (n - 2)) in
  let half = t_quantile (0.5 +. level /. 2.) (n - 2) *. s /. sqrt sxx in
  { b; lo = b -. half; hi = b +. half; scatter = s }

(* n growths shared over [levels] rates evenly spaced in log from low to high. *)
let design ~n ~low ~high ~levels : float array =
  let v = Array.init levels (fun i ->
      if levels = 1 then low
      else exp (log low +. (log high -. log low) *. float_of_int i /. float_of_int (levels - 1))) in
  Array.init n (fun i -> v.(i mod levels))

let furnace_days ~span (rates : float array) =
  Array.fold_left (fun acc r -> acc +. span /. r) 0. rates /. 24.

(* Power of the two sided permutation test, with one shared chance distribution of rho
   (valid because simulated sizes are never tied), as in analysis.power. *)
let power ?(draws = 4000) ?(n_null = 20000) ?(alpha = 0.05) ~seed ~slope ~scatter (rates : float array) =
  let st = Random.State.make [| seed |] in
  let m = Array.length rates in
  let rx = ranks rates in
  let gauss () =
    let u1 = Random.State.float st 1. and u2 = Random.State.float st 1. in
    sqrt (-2. *. log (1. -. u1)) *. cos (2. *. Float.pi *. u2) in
  let null = Array.init n_null (fun _ ->
      let p = Array.init m (fun i -> float_of_int (i + 1)) in
      for i = m - 1 downto 1 do
        let j = Random.State.int st (i + 1) in
        let t = p.(i) in p.(i) <- p.(j); p.(j) <- t
      done;
      abs_float (pearson rx p)) in
  Array.sort compare null;
  let count_at_least v = (* entries of the sorted null with value >= v *)
    let lo = ref 0 and hi = ref n_null in
    while !lo < !hi do
      let mid = (!lo + !hi) / 2 in
      if null.(mid) < v then lo := mid + 1 else hi := mid
    done;
    n_null - !lo in
  let hits = ref 0 in
  for _ = 1 to draws do
    let logs = Array.map (fun r -> slope *. log10 r +. scatter *. gauss ()) rates in
    let rho = abs_float (pearson rx (ranks logs)) in
    let p = float_of_int (count_at_least (rho -. 1e-12) + 1) /. float_of_int (n_null + 1) in
    if p <= alpha then incr hits
  done;
  float_of_int !hits /. float_of_int draws

(* Exact two sided permutation p value: every ordering of the observed sizes, by Heap's
   algorithm, as analysis.permutation_p_exact. Feasible for up to about 9 points. *)
let permutation_p_exact (x : float array) (y : float array) : float =
  let n = Array.length y in
  if n > 9 then invalid_arg "too many points to enumerate";
  let rx = ranks x and observed = abs_float (spearman x y) in
  let a = Array.copy y and c = Array.make n 0 in
  let hits = ref 0 and total = ref 0 in
  let visit () =
    incr total;
    if abs_float (pearson rx (ranks a)) >= observed -. 1e-12 then incr hits in
  visit ();
  let i = ref 0 in
  while !i < n do
    if c.(!i) < !i then begin
      let j = if !i mod 2 = 0 then 0 else c.(!i) in
      let t = a.(j) in a.(j) <- a.(!i); a.(!i) <- t;
      visit ();
      c.(!i) <- c.(!i) + 1;
      i := 0
    end else begin
      c.(!i) <- 0;
      incr i
    end
  done;
  float_of_int !hits /. float_of_int !total
