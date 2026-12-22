	// SY: keep private attendance originals out of model and tool context.
	syAttendance := request.AgentID != "" && request.AgentID == os.Getenv("SY_ATTENDANCE_AGENT")
	if customAgent != nil {
		for _, name := range customAgent.Config.SelectedSkills {
			if name == "sy-paper" { syAttendance = true }
		}
	}
	// Keep attendance originals out of the procurement sandbox, even on a stale client.
	if !syAttendance && customAgent != nil && os.Getenv("SY_ATTENDANCE_AGENT") != "" {
		procurement := false
		for _, name := range customAgent.Config.SelectedSkills {
			if name == "sy-generate" || name == "sy-import" || name == "sy-query" { procurement = true }
		}
		if procurement {
			match := func(s string) bool {
				s = strings.Join(strings.Fields(s), "")
				for _, term := range []string{"核对考勤","考勤核对","考勤审核","审核考勤","考勤报表","考勤表","出勤表","考勤核查","考勤统计"} {
					if strings.Contains(s, term) { return true }
				}
				return false
			}
			wrong := match(request.Query)
			for _, f := range request.AttachmentUploads { wrong = wrong || match(f.FileName) }
			for _, id := range request.AttachmentIDs {
				if wrong {break}
				if doc, e := h.temporaryDocuments.Get(ctx,session.TenantID,sessionID,id); e==nil && doc!=nil && match(doc.FileName) {wrong=true}
			}
			if wrong {
				return nil,nil,errors.NewBadRequestError("当前是采购助手。请在 WeKnora 新建对话，选择「森远考勤审核助手」后重新上传照片和钉钉月报。")
			}
		}
	}
	if syAttendance {
		if customAgent == nil || customAgent.ID != os.Getenv("SY_ATTENDANCE_AGENT") || session.TenantID != 10000 || session.UserID == "" || calledWithAPIKey(ctx) {
			return nil,nil,errors.NewForbiddenError("仅限考勤助手本人会话")
		}
		role := types.TenantRoleFromContext(ctx)
		if role != types.TenantRoleOwner && role != types.TenantRoleAdmin {
			return nil,nil,errors.NewForbiddenError("当前考勤试点仅限管理人员")
		}
		if sessionID == "" || filepath.Base(sessionID)!=sessionID || strings.Contains(sessionID,".") {
			return nil,nil,errors.NewBadRequestError("会话无效")
		}
		total := len(request.Images)+len(request.AttachmentUploads)+len(request.AttachmentIDs)
		if total>10 {return nil,nil,errors.NewBadRequestError("一次最多十份文件")}
		if total>0 {
			root := filepath.Join("/attendance",sessionID)
			if err:=os.MkdirAll(root,0700);err!=nil {return nil,nil,errors.NewInternalServerError("无法访问考勤工作区")}
			// Reject a different session owner, even on a reused folder.
			ownerPath:=filepath.Join(root,"owner")
			if owner,e:=os.ReadFile(ownerPath); e==nil && string(owner)!=session.UserID {
				return nil,nil,errors.NewForbiddenError("考勤文件归属冲突")
			}
			if err:=os.WriteFile(ownerPath,[]byte(session.UserID),0600);err!=nil{return nil,nil,errors.NewInternalServerError("无法记录文件归属")}
			tmp,e:=os.MkdirTemp(root,".pending-")
			if e!=nil{return nil,nil,errors.NewInternalServerError("无法接收附件")}
			defer os.RemoveAll(tmp)
			index:=0
			size:=0
			save := func(b []byte) bool {
				size+=len(b)
				if len(b)==0 || len(b)>15<<20 || size>50<<20{return false}
				ext:=""
				switch http.DetectContentType(b){
				case "image/jpeg","image/png": ext=".photo"
				case "application/zip": ext=".xlsx"
				default:return false
				}
				index++
				return os.WriteFile(filepath.Join(tmp,fmt.Sprintf("%02d%s",index,ext)),b,0600)==nil
			}
			bad:=errors.NewBadRequestError("请上传清晰的 JPEG、PNG 或原版 XLSX，单份不超过15MB")
			for _,im:=range request.Images{
				_,data,ok:=strings.Cut(im.Data,","); if !ok{data=im.Data}
				b,e:=base64.StdEncoding.DecodeString(data)
				if e!=nil || !save(b){return nil,nil,bad}
			}
			for _,a:=range request.AttachmentUploads{
				_,data,ok:=strings.Cut(a.Data,","); if !ok{data=a.Data}
				b,e:=base64.StdEncoding.DecodeString(data)
				if e!=nil || !save(b){return nil,nil,bad}
			}
			for _,id:=range request.AttachmentIDs{
				f,_,e:=h.temporaryDocuments.OpenFile(ctx,session.TenantID,sessionID,id)
				if e!=nil{return nil,nil,bad}
				b,e:=io.ReadAll(io.LimitReader(f,(15<<20)+1));f.Close()
				if e!=nil || !save(b){return nil,nil,bad}
			}
			dest:=filepath.Join(root,fmt.Sprintf("batch-%d",time.Now().UnixNano()))
			if os.Rename(tmp,dest)!=nil{return nil,nil,errors.NewInternalServerError("考勤附件保存失败")}
			request.Images=nil;request.AttachmentUploads=nil;request.AttachmentIDs=nil
			modelQuery=request.Query+fmt.Sprintf("\n【已在内网收到本轮%d份原件，请依次调用考勤工具。两类齐全时先生成标准待复核 Excel 并附下载链接，勿自行读取原件】",total)
			request.Query=modelQuery
		} else {
			switch strings.Trim(request.Query, " ，。!！?？\n\t") {
			case "都没问题","没问题","都对","确认","好的","导出为 Excel","导出Excel","导出为Excel":
				modelQuery = request.Query+"\n【未指定规则变更。仅调用 sy_kq_report 空参数重出标准待复核表，保留所有疑点，禁止认定审核通过。】"
			}
		}
	}


