import React, {useState} from "react";
import {createRoot} from "react-dom/client";
import "./style.css";
function App(){
 const [token,setToken]=useState(localStorage.token||"");
 const [city,setCity]=useState("Hyderabad"),[diet,setDiet]=useState("veg");
 const [allergens,setAllergens]=useState("peanut"),[budget,setBudget]=useState(500);
 const [chat,setChat]=useState([{role:"assistant",text:"Hi! I'm Genie. Tell me what you'd like to eat."}]);
 const [message,setMessage]=useState(""),[restaurants,setRestaurants]=useState([]),[cart,setCart]=useState({items:[],total:0});
 const [busy,setBusy]=useState(false);
 const headers=()=>({"Content-Type":"application/json","Authorization":"Bearer "+token});
 async function api(path,opts={}){let r=await fetch("http://localhost:8000"+path,{...opts,headers:{...headers(),...(opts.headers||{})}});let j=await r.json();if(!r.ok)throw Error(j.detail||"Request failed");return j}
 async function login(){let j=await fetch("http://localhost:8000/api/eval/token",{method:"POST",headers:{"Content-Type":"application/json"},body:JSON.stringify({diet,allergens:allergens.split(",").map(x=>x.trim()).filter(Boolean),city,budget})}).then(r=>r.json());setToken(j.token);localStorage.token=j.token}
 async function refresh(){setCart(await api("/api/cart"))}
 async function send(){
  if(!message.trim()||!token)return;
  const text=message;setMessage("");setChat(c=>[...c,{role:"user",text}]);setBusy(true);
  try{
   const low=text.toLowerCase();
   if(low.includes("yes") && window.pendingConfirmation){
    let out=await api("/api/orders/place",{method:"POST",body:JSON.stringify({confirmation_id:window.pendingConfirmation})});
    window.pendingConfirmation=null;setChat(c=>[...c,{role:"assistant",text:`Order placed! Your order ID is ${out.order_id}.`}]);await refresh();
   }else{
    let cityParam=city;
    let veg= diet==="veg"||diet==="jain";
    let maxPrice=Number((text.match(/(?:under|below|within)\s*₹?\s*(\d+)/i)||[])[1]||budget);
    let eta=Number((text.match(/(\d+)\s*minutes?/i)||[])[1]||999);
    let rs=await api(`/api/restaurants?city=${encodeURIComponent(cityParam)}&veg=${veg}&max_price=${maxPrice}&max_eta=${eta}`);
    setRestaurants(rs.slice(0,5));
    let answer=rs.length?`I found ${rs.length} matching restaurants. Choose a restaurant below, then select a dish. I'll check your diet and allergens before adding it.`:"I couldn't find a matching open restaurant. Try a wider budget or delivery time.";
    if(!/\b(what|something|food|order|want|find|spicy|dinner|lunch|breakfast)\b/i.test(text))answer="Could you clarify what food or cuisine you would like?";
    setChat(c=>[...c,{role:"assistant",text:answer}]);
   }
  }catch(e){setChat(c=>[...c,{role:"assistant",text:"I couldn't complete that safely: "+e.message}])}
  setBusy(false);
 }
 async function menu(rid){let m=await api(`/api/restaurants/${rid}/menu`);setRestaurants(prev=>prev.map(r=>r.id===rid?{...r,menu:m.safe_dishes}:r))}
 async function add(id){try{await api("/api/cart/items",{method:"POST",body:JSON.stringify({dish_id:id,quantity:1})});await refresh()}catch(e){alert(e.message)}}
 async function preview(){try{let p=await api("/api/orders/preview",{method:"POST",body:JSON.stringify({})});window.pendingConfirmation=p.confirmation_id;setChat(c=>[...c,{role:"assistant",text:`Cart preview: ${p.items.map(x=>`${x.quantity} × ${x.name}`).join(", ")}. Total ₹${p.total}. Reply YES to place this order.`}])}catch(e){alert(e.message)}}
 return <div className="app"><header><div><b>🍲 Twiggy Genie</b><small>AI food ordering assistant</small></div><span>DATASET · 120 RESTAURANTS · 3,000 DISHES</span></header>
 {!token?<section className="login"><h1>Welcome to Genie</h1><p>Set your food preferences to start ordering safely.</p><div className="fields"><label>City<select value={city} onChange={e=>setCity(e.target.value)}>{["Bengaluru","Mumbai","Delhi","Hyderabad","Chennai","Pune"].map(x=><option>{x}</option>)}</select></label><label>Diet<select value={diet} onChange={e=>setDiet(e.target.value)}>{["veg","jain","eggetarian","nonveg"].map(x=><option>{x}</option>)}</select></label><label>Allergens (comma separated)<input value={allergens} onChange={e=>setAllergens(e.target.value)}/></label><label>Default budget (₹)<input type="number" value={budget} onChange={e=>setBudget(+e.target.value)}/></label></div><button onClick={login}>Create demo session</button></section>:
 <main><section className="chat"><h2>Chat with Genie</h2><div className="messages">{chat.map(x=><div className={x.role}>{x.text}</div>)}</div><div className="composer"><input value={message} onChange={e=>setMessage(e.target.value)} onKeyDown={e=>e.key==="Enter"&&send()} placeholder="e.g. spicy vegetarian food under ₹300"/><button disabled={busy} onClick={send}>Send</button></div><h3>Restaurants & dishes</h3><div className="results">{restaurants.map(r=><article><b>{r.name}</b><small>{r.cuisine} · ⭐ {r.rating} · ETA {r.delivery_eta_minutes} min</small><button className="secondary" onClick={()=>menu(r.id)}>View menu</button>{(r.menu||[]).slice(0,6).map(d=><div className="dish"><span>{d.name}<small>₹{d.price} · spice {d.spice_level}/5</small></span><button onClick={()=>add(d.id)}>Add</button></div>)}</article>)}</div></section>
 <aside><h2>Live cart</h2>{cart.items.map(x=><div className="cartrow"><span>{x.dish.name} × {x.quantity}</span><b>₹{x.line_total}</b></div>)}<hr/><h2>Total ₹{cart.total}</h2><button onClick={preview} disabled={!cart.items.length}>Preview order</button><p className="hint">Genie always previews your cart and waits for your YES before ordering.</p><button className="secondary" onClick={refresh}>Refresh cart</button></aside></main>}
 <footer>Built using the Twiggy Genie dataset · Demo commerce interface</footer></div>
}
createRoot(document.getElementById("root")).render(<App/>);
